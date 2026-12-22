"""本地模型（Ollama）与 Claude 的对比测试：同一份 prompt / schema / 原文材料，比较引用核对、写法和耗时。

    .venv\\Scripts\\python scripts/compare_local_llm.py MSFT AAPL --providers ollama
    .venv\\Scripts\\python scripts/compare_local_llm.py MSFT AAPL --providers claude   # 走 run_json_task，结果进 llm_cache

- 不写结果表（公司画像、风险条目等）：只调用模型、核对引用、统计。
- Claude 一侧经 run_json_task，会写 llm_cache / llm_usage；之后正式批量抽取命中缓存，不重复调用。
- Ollama 一侧不进 llm_cache（避免正式抽取误用本地结果），原始输出存到 data/llm_compare/。
- 报告：data/llm_compare/report.md（读取两边已有的结果，缺哪边就标“未运行”）。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings
from app.db import SessionLocal
from app.extraction.common import SYSTEM_PROMPT, CitationStats, verify_citations
from app.llm import service
from app.llm.base import ChatMessage, LLMError, LLMRequest
from app.llm.ollama import OllamaProvider
from app.llm.router import resolve_route
from app.models import LLMCache, LLMUsageRow
from app.pipeline.extract import iter_specs, make_plan

DEFAULT_TASKS = ["extract_company_profile", "extract_risk_factors", "compare_risk_factors"]
BANNED = ["原文称", "原文", "公司表示", "公司称", "管理层表示", "根据", "公司自述", "未说明", "未披露"]
DIGIT = re.compile(r"\d")


def out_dir() -> Path:
    d = get_settings().data_dir / "llm_compare"
    d.mkdir(parents=True, exist_ok=True)
    return d


def key(spec) -> str:
    return f"{spec.bundle.company.ticker}_{spec.task}_{spec.filing.form}_{spec.filing.filing_date}"


def walk_texts(o: Any) -> list[str]:
    if isinstance(o, dict):
        return [t for k, v in o.items() if k not in ("citations", "id", "category", "importance", "status",
                                                      "metric_ref", "direction") for t in walk_texts(v)]
    if isinstance(o, list):
        return [t for v in o for t in walk_texts(v)]
    return [o] if isinstance(o, str) and o.strip() else []


def check_citations(o: Any, spec, stats: CitationStats) -> None:
    if isinstance(o, dict):
        if "citations" in o:
            verify_citations(o.get("citations"), spec.bundle, stats)
        for k, v in o.items():
            if k != "citations":
                check_citations(v, spec, stats)
    elif isinstance(o, list):
        for v in o:
            check_citations(v, spec, stats)


def coverage(schema: dict[str, Any], data: Any) -> tuple[int, int]:
    """有 id 枚举的数组：模型返回了多少个不同的编号 / 应返回多少个。"""
    got = need = 0
    if schema.get("type") == "object":
        for k, sub in schema.get("properties", {}).items():
            g, n = coverage(sub, (data or {}).get(k) if isinstance(data, dict) else None)
            got, need = got + g, need + n
    elif schema.get("type") == "array":
        ids = schema["items"].get("properties", {}).get("id", {}).get("enum")
        if ids and not (len(ids) == 1 and ids[0].endswith("0")):
            need = len(ids)
            got = len({x.get("id") for x in (data or []) if isinstance(x, dict)} & set(ids))
    return got, need


def evaluate(spec, data: dict[str, Any]) -> dict[str, Any]:
    stats = CitationStats()
    cov = coverage(spec.schema, data)
    check_citations(data, spec, stats)
    texts = walk_texts(data)
    # 只统计中文说明字段（产品名等英文短名不算）
    zh = [t for t in texts if re.search(r"[一-鿿]", t)]
    reasons: dict[str, int] = {}
    for r in stats.rejected:
        reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1
    return {
        "citations_total": stats.total, "citations_verified": stats.verified, "rejected_reasons": reasons,
        "items": len(texts), "avg_zh_len": round(sum(len(t) for t in zh) / len(zh), 1) if zh else None,
        "max_zh_len": max((len(t) for t in zh), default=0),
        "banned_phrases": sum(any(b in t for b in BANNED) for t in zh),
        "with_digits": sum(bool(DIGIT.search(t)) for t in zh),
        "coverage": cov,
        "importance": _importance(data),
        "examples": zh[:8],
    }


def _importance(data: Any) -> dict[str, int]:
    out: dict[str, int] = {}
    for x in (data.get("risks") or data.get("added") or []) if isinstance(data, dict) else []:
        if isinstance(x, dict) and x.get("importance"):
            out[x["importance"]] = out.get(x["importance"], 0) + 1
    return out


def run_ollama(spec, model: str) -> dict[str, Any]:
    req = LLMRequest(task=spec.task, messages=[ChatMessage("user", spec.prompt)], stable_system=SYSTEM_PROMPT)
    route = resolve_route(spec.task)
    t0 = time.monotonic()
    try:
        r = OllamaProvider().complete_json(req, spec.schema, model=model, effort=None, max_tokens=route.max_tokens)
    except LLMError as e:
        return {"ok": False, "error": str(e)[:500], "seconds": round(time.monotonic() - t0, 1)}
    return {"ok": True, "data": r.data, "model": r.model, "seconds": round(time.monotonic() - t0, 1),
            "input_tokens": r.usage.input_tokens, "output_tokens": r.usage.output_tokens}


def run_claude(session, spec) -> dict[str, Any]:
    t0 = time.monotonic()
    ctx = service.TaskContext(spec.bundle.company.id, spec.bundle.company.ticker, spec.filing.accession_number)
    try:
        res = service.run_json_task(session, task=spec.task, prompt_version=spec.prompt_version, system=SYSTEM_PROMPT,
                                    prompt=spec.prompt, schema=spec.schema, ctx=ctx)
    except LLMError as e:
        return {"ok": False, "error": str(e)[:500], "seconds": round(time.monotonic() - t0, 1)}
    u = res.cache.usage or {}
    return {"ok": True, "data": res.data, "model": res.cache.model, "called": res.called,
            "seconds": round(time.monotonic() - t0, 1) if res.called else u.get("duration_s"),
            "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens")}


def claude_cached(session, spec) -> dict[str, Any] | None:
    route = resolve_route(spec.task)
    h = service.input_hash(SYSTEM_PROMPT, spec.prompt, spec.schema)
    row = session.execute(select(LLMCache).where(LLMCache.task_type == spec.task, LLMCache.input_hash == h,
                                                 LLMCache.model == route.model,
                                                 LLMCache.prompt_version == spec.prompt_version)).scalar_one_or_none()
    if row is None:
        return None
    u = row.usage or {}
    tin = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    run = session.execute(select(LLMUsageRow).where(
        LLMUsageRow.task_type == spec.task, LLMUsageRow.accession_number == spec.filing.accession_number,
        LLMUsageRow.cache_hit.is_(False), LLMUsageRow.error.is_(None), LLMUsageRow.model.like("claude%"))
        .order_by(LLMUsageRow.id.desc()).limit(1)).scalar_one_or_none()
    secs = round(run.duration_ms / 1000, 1) if run and run.duration_ms else None
    return {"ok": True, "data": row.output, "model": row.model, "seconds": secs,
            "input_tokens": tin, "output_tokens": u.get("output_tokens")}


def fmt(e: dict[str, Any] | None, side: dict[str, Any] | None) -> list[str]:
    if side is None:
        return ["未运行"] * 8
    if not side.get("ok"):
        return [f"失败：{side.get('error', '')[:60]}"] + [""] * 7
    pct = f"{e['citations_verified']}/{e['citations_total']}" if e else ""
    got, need = e["coverage"]
    return [f"{got}/{need}" if need else "—", pct, str(e["avg_zh_len"]), str(e["max_zh_len"]), str(e["banned_phrases"]), str(e["with_digits"]),
            str(side.get("seconds") or "—"), f"{side.get('input_tokens') or '—'}/{side.get('output_tokens') or '—'}"]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("tickers", nargs="+")
    ap.add_argument("--providers", default="ollama", help="ollama,claude；none = 只根据已有结果重新生成报告")
    ap.add_argument("--tasks", default=",".join(DEFAULT_TASKS))
    ap.add_argument("--model", default="qwen3.5:9b")
    args = ap.parse_args()
    providers = args.providers.split(",")
    tasks = args.tasks.split(",")
    d = out_dir()
    rows: list[str] = []
    with SessionLocal() as s:
        for t in args.tickers:
            specs = [sp for sp in iter_specs(s, make_plan(s, t)) if sp.task in tasks]
            for spec in specs:
                k = key(spec)
                f_local = d / f"{k}.ollama.json"
                if "ollama" in providers:
                    print(f"[ollama] {k}（{args.model}）…", flush=True)
                    res = run_ollama(spec, args.model)
                    f_local.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
                    print(f"   {'完成' if res['ok'] else '失败'} {res.get('seconds')}s {res.get('error', '')[:120]}", flush=True)
                if "claude" in providers:
                    print(f"[claude] {k} …", flush=True)
                    res = run_claude(s, spec)
                    print(f"   {'完成' if res['ok'] else '失败'} {res.get('seconds')}s", flush=True)
                local = json.loads(f_local.read_text(encoding="utf-8")) if f_local.exists() else None
                claude = claude_cached(s, spec)
                ev_l = evaluate(spec, local["data"]) if local and local.get("ok") else None
                ev_c = evaluate(spec, claude["data"]) if claude else None
                (d / f"{k}.eval.json").write_text(json.dumps({"ollama": ev_l, "claude": ev_c}, ensure_ascii=False,
                                                             indent=1), encoding="utf-8")
                rows.append(f"| {k} | Claude | " + " | ".join(fmt(ev_c, claude)) + " |")
                rows.append(f"| {k} | Qwen | " + " | ".join(fmt(ev_l, local)) + " |")
    head = ("| 任务 | 模型 | 条目覆盖 | 引用通过 | 中文平均字数 | 最长 | 引导语 / 空话 | 含数字 | 耗时 s | 输入/输出 tokens |\n"
            "|---|---|---|---|---|---|---|---|---|---|")
    report = f"# 本地模型对比（{args.model} vs Claude）\n\n{head}\n" + "\n".join(rows) + "\n"
    (d / "report.md").write_text(report, encoding="utf-8")
    print("\n" + report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
