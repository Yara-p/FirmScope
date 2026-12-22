"""阶段 3 抽取管道：申报原文 → 确定性步骤 → LLM 抽取（SPEC 6.1 额度保护、6.2）。

用法（在 backend/ 下）：
    .venv\\Scripts\\python -m app.pipeline.extract MSFT AAPL --dry-run   # 只列出需要的 LLM 调用，不调用
    .venv\\Scripts\\python -m app.pipeline.extract MSFT AAPL             # 串行执行

- 处理范围：最近 2 份 10-K（风险因素年度对比需要上一份）+ 最新 10-K 之后的 10-Q；MD&A 只抽最新 10-K。
  （言行对照已删除，用户 2026-12-08。）
- 每个 LLM 任务在 extraction_jobs 里一行；done 的跳过（每份申报只处理一次），llm_cache 兜底去重。
- 批量调用串行，间隔见 config/llm_routing.yaml 的 claude_code.batch_interval_seconds。
- 遇到限流：立即停止整个批处理（退出码 2），任务保持 pending；恢复后重新运行同一命令，从断点继续。
- 超过用量软上限（soft_limit_tokens_5h / 7d）时同样暂停并提示。
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import load_yaml_config
from app.db import SessionLocal
from app.extraction import deterministic as det
from app.extraction.common import approx_tokens
from app.extraction.summaries import company_summary_spec, financial_summary_spec
from app.extraction.tasks import (
    PROMPT_VERSIONS,
    TaskSpec,
    mdna_spec,
    profile_spec,
    risk_compare_spec,
    risk_summary_spec,
    segments_fallback_spec,
)
from app.llm.base import LLMError, LLMNotConfigured, LLMRateLimited
from app.llm.router import resolve_route
from app.llm.service import pause_state
from app.models import Company, ExtractionJob, Filing, LLMUsageRow, MetricValue
from app.pipeline.filing_text import ensure_sections, find_section

TEN_K_COUNT = 2


class SoftLimitReached(Exception):
    pass


@dataclass
class Plan:
    company: Company
    ten_ks: list[Filing]
    ten_qs: list[Filing]


def make_plan(session: Session, ticker: str) -> Plan:
    company = session.execute(select(Company).where(Company.ticker == ticker.upper())).scalar_one_or_none()
    if company is None:
        raise SystemExit(f"{ticker}：数据库中没有该公司，请先运行 python -m app.pipeline.run {ticker}")
    ks = session.execute(select(Filing).where(Filing.company_id == company.id, Filing.form == "10-K")
                         .order_by(Filing.filing_date.desc()).limit(TEN_K_COUNT)).scalars().all()
    if not ks:
        raise SystemExit(f"{ticker}：没有 10-K")
    qs = session.execute(select(Filing).where(Filing.company_id == company.id, Filing.form == "10-Q",
                                              Filing.filing_date > ks[0].filing_date)
                         .order_by(Filing.filing_date.desc()).limit(1)).scalars().all()
    for f in [*ks, *qs]:
        fill_fiscal_period(session, f)
    session.commit()
    return Plan(company, list(ks), list(qs))


def fill_fiscal_period(session: Session, f: Filing) -> None:
    """filings.fiscal_year / fiscal_period 为空时，按 metric_values 中报告期末相同的期间补上（确定性对应，不估算）。"""
    if f.fiscal_year is not None or f.report_date is None:
        return
    ptype = "FY" if f.form.startswith("10-K") else "Q"
    row = session.execute(select(MetricValue.fiscal_year, MetricValue.fiscal_period).where(
        MetricValue.company_id == f.company_id, MetricValue.period_type == ptype,
        MetricValue.period_end == f.report_date, MetricValue.metric_id == "revenue")).first()
    if row is not None:
        f.fiscal_year, f.fiscal_period = row[0], row[1]


# ---------------------------------------------------------------- 任务生成（按依赖顺序，逐个产出）

def iter_specs(session: Session, plan: Plan) -> Iterator[TaskSpec]:
    """确定性步骤在这里顺带完成；每产出一个 TaskSpec，调用方决定执行或只计数。"""
    c = plan.company
    subs = det.company_submissions(c)
    secs = {f.id: ensure_sections(session, f) for f in plan.ten_ks + plan.ten_qs}
    for f in plan.ten_ks:
        det.filing_check(session, c, f, secs[f.id], subs)

    latest = plan.ten_ks[0]
    item1, item8 = find_section(secs[latest.id], "1"), find_section(secs[latest.id], "8")
    segs = det.store_segments(session, c, latest)
    primary = [(s.member, s.name) for s in sorted(segs, key=lambda s: s.seq) if s.role == "primary"]
    if not primary and item8 is not None:
        spec = segments_fallback_spec(c, latest, item8)
        if spec:
            yield spec
    if item1 is not None:
        axis = next((s.axis for s in segs if s.role == "primary"), None)
        products = [(s.member, s.name) for s in sorted(segs, key=lambda s: s.seq) if s.role == "product"]
        yield profile_spec(c, latest, item1, item8, primary, axis, products)

    # 风险因素
    r_latest = find_section(secs[latest.id], "1A")
    if r_latest is not None:
        blocks, rows = det.store_risk_items(session, c, latest, r_latest)
        if blocks:
            yield risk_summary_spec(c, latest, r_latest, blocks, rows)
        if len(plan.ten_ks) > 1:
            prior = plan.ten_ks[1]
            r_prior = find_section(secs[prior.id], "1A")
            if r_prior is not None:
                ob, orows = det.store_risk_items(session, c, prior, r_prior)
                matches, comp = det.store_comparison(session, c, latest, prior, blocks, ob, rows, orows)
                spec = risk_compare_spec(c, latest, r_latest, prior, r_prior, matches, comp, rows, summarize_new=False)
                if spec:
                    yield spec
        for q in plan.ten_qs:
            rq = find_section(secs[q.id], "1A", part="II")
            if rq is None:
                continue
            qb, qrows = det.store_risk_items(session, c, q, rq)
            matches, comp = det.store_comparison(session, c, q, latest, qb, blocks, qrows, rows)
            spec = risk_compare_spec(c, q, rq, latest, r_latest, matches, comp, qrows, summarize_new=True)
            if spec:
                yield spec

    # MD&A（只抽最新 10-K）
    item7 = find_section(secs[latest.id], "7")
    if item7 is not None:
        yield mdna_spec(c, latest, item7)

    # 财务小结 → 综合总结（用户 2026-12-04）：放在最后，综合总结要读前面所有结果；输入变了才重新生成
    spec = financial_summary_spec(session, c, latest)
    if spec:
        yield spec
    spec = company_summary_spec(session, c, latest)
    if spec:
        yield spec


# ---------------------------------------------------------------- 执行

def _job(session: Session, spec: TaskSpec) -> ExtractionJob:
    c = spec.bundle.company
    job = session.execute(select(ExtractionJob).where(ExtractionJob.company_id == c.id,
                                                      ExtractionJob.filing_id == spec.filing.id,
                                                      ExtractionJob.task == spec.task)).scalar_one_or_none()
    if job is None:
        job = ExtractionJob(company_id=c.id, filing_id=spec.filing.id, task=spec.task, status="pending", llm_calls=0)
        session.add(job)
        session.commit()
    return job


def tokens_since(session: Session, delta: timedelta) -> int:
    since = datetime.now(UTC) - delta
    v = session.execute(select(func.coalesce(func.sum(LLMUsageRow.input_tokens + LLMUsageRow.output_tokens
                                                      + LLMUsageRow.cache_read_tokens
                                                      + LLMUsageRow.cache_creation_tokens), 0))
                        .where(LLMUsageRow.created_at >= since, LLMUsageRow.cache_hit.is_(False))).scalar_one()
    return int(v or 0)


def check_soft_limits(session: Session) -> None:
    usage = load_yaml_config("llm_routing").get("usage") or {}
    for key, delta, label in (("soft_limit_tokens_5h", timedelta(hours=5), "最近 5 小时"),
                              ("soft_limit_tokens_7d", timedelta(days=7), "最近 7 天")):
        limit = usage.get(key)
        if limit and tokens_since(session, delta) >= int(limit):
            raise SoftLimitReached(f"{label}本 App 用量已超过软上限（{int(limit):,} tokens），批处理暂停。"
                                   "调高 config/llm_routing.yaml 的上限或稍后再运行。")


def preflight() -> None:
    """正式运行前确认 AI 可用：优先本机 Claude Code 订阅登录；没有订阅时用 .env 里用户自己的 ANTHROPIC_API_KEY
    （按用量计费，app/llm/access.py）；都没有 → LLMNotReady（LLMNotConfigured 子类）。"""
    from app.llm.access import ai_status, require_ready
    require_ready(ai_status(force=True))


def run(tickers: list[str], dry_run: bool, cache_only: bool = False, force: bool = False) -> int:
    from app.pipeline.refresh import snapshot_current, write_snapshot

    if not dry_run and not cache_only and any(resolve_route(t).provider in ("claude_code", "claude_api") for t in PROMPT_VERSIONS):
        try:
            preflight()
        except LLMNotConfigured as e:
            print(f"无法开始：{e}")
            return 3
    interval = float((load_yaml_config("llm_routing").get("claude_code") or {}).get("batch_interval_seconds", 5))
    total_calls, total_tokens = 0, 0
    exit_code = 0
    for t in tickers:
        with SessionLocal() as session:
            plan = make_plan(session, t)
            print(f"\n== {plan.company.ticker}：10-K {[f.fiscal_year for f in plan.ten_ks]}，"
                  f"10-Q {[str(q.filing_date) for q in plan.ten_qs] or '无（最新 10-K 之后没有 10-Q）'}")
            # 用户 2026-12-04：上次完整抽取后没有新的 10-K / 10-Q、prompt 也没改，就整家跳过（连确定性步骤也不重做）
            if not dry_run and not cache_only and not force and snapshot_current(session, plan.company):
                print("  跳过：上次抽取后没有新申报（--force 强制重跑）")
                continue
            company_failed = False
            try:
                for spec in iter_specs(session, plan):
                    route = resolve_route(spec.task, session=session)
                    job = _job(session, spec)
                    cached = spec.cached(session, route.model)
                    # 输入变了（例如小结的材料随前面的抽取而变）时即使版本相同也要重做：只有同一输入已有缓存才跳过
                    # 用量面板换了模型时：同一输入已用别的模型完成过也跳过（只有新申报 / 输入变化才用新模型）
                    if (job.status == "done" and job.prompt_version == spec.prompt_version and not dry_run
                            and (cached or spec.cached(session, None))):
                        print(f"  跳过（已完成）  {spec.task:<24} {spec.filing.form} FY{spec.filing.fiscal_year}")
                        continue
                    if cache_only and not cached:
                        print(f"  跳过（无缓存）  {spec.task:<24} {spec.filing.form} FY{spec.filing.fiscal_year}")
                        continue
                    est = approx_tokens(spec.prompt)
                    tag = "命中缓存" if cached else f"需调用 {route.model}，输入约 {est:,} tokens"
                    if dry_run:
                        print(f"  {spec.task:<24} {spec.filing.form} FY{spec.filing.fiscal_year}：{tag}")
                        if not cached:
                            total_calls += 1
                            total_tokens += est
                        continue
                    if not cached:
                        if pause_state(session):
                            raise LLMRateLimited("批处理处于限流暂停期")
                        check_soft_limits(session)
                    print(f"  执行 {spec.task:<24} {spec.filing.form} FY{spec.filing.fiscal_year}（{tag}）…", flush=True)
                    try:
                        result, stats = spec.run(session)
                    except (LLMRateLimited, LLMNotConfigured, SoftLimitReached):
                        raise
                    except LLMError as e:
                        job.status, job.error = "failed", str(e)[:2000]
                        session.commit()
                        print(f"    失败：{e}")
                        exit_code = 1
                        company_failed = True
                        continue
                    job.status, job.error, job.prompt_version = "done", None, spec.prompt_version
                    job.llm_calls += int(result.called)
                    session.commit()
                    print(f"    完成：引用 {stats.verified}/{stats.total} 条核对通过"
                          + (f"，{len(stats.rejected)} 条无法核对已丢弃" if stats.rejected else ""))
                    if result.called:
                        total_calls += 1
                        time.sleep(interval)
                if not dry_run and not cache_only and not company_failed:
                    write_snapshot(session, plan.company)
            except LLMRateLimited as e:
                session.rollback()
                p = pause_state(session)
                print(f"\n已暂停：{e}")
                if p:
                    print(f"  预计恢复：{p['resets_at_text'] or p['paused_until']}。恢复后重新运行同一命令，从断点继续。")
                return 2
            except SoftLimitReached as e:
                print(f"\n已暂停：{e}")
                return 2
            except LLMNotConfigured as e:
                print(f"\n无法调用 LLM：{e}")
                return 3
    if dry_run:
        print(f"\n合计需要调用约 {total_calls} 次，输入约 {total_tokens:,} tokens（粗估）。")
    else:
        print(f"\n完成，本次实际调用 {total_calls} 次。")
    return exit_code


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="FirmScope 阶段 3 LLM 抽取")
    parser.add_argument("tickers", nargs="+")
    parser.add_argument("--dry-run", action="store_true", help="只列出需要的 LLM 调用，不调用")
    parser.add_argument("--cache-only", action="store_true",
                        help="只把 llm_cache 里已有的结果写入结果表，不调用 LLM（缺缓存的任务跳过）")
    parser.add_argument("--force", action="store_true", help="没有新申报也重新检查每个任务")
    args = parser.parse_args(argv)
    return run(args.tickers, args.dry_run, cache_only=args.cache_only, force=args.force)


if __name__ == "__main__":
    sys.exit(main())
