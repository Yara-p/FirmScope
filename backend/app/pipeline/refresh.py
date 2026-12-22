"""已入库公司的增量更新（用户 2026-12-04）。

打开公司页时：
- SEC 上没有新的 10-K / 10-Q（与库里的申报比较）→ 什么都不重跑，直接用上次入库的内容；
- 有新申报 → 后台自动更新：下载并重算 XBRL 指标；公司做过 LLM 抽取的，接着跑抽取（只处理新申报和受影响的任务）。
SEC 申报列表每家公司每天最多请求一次（submissions 缓存 24 小时）。

抽取完成后写一行快照（extraction_jobs.task = "_snapshot"，filing_id = 当时最新的 10-K / 10-Q），
CLI 再运行时快照对得上就整家跳过，连确定性步骤也不重做。
"""

from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.data_sources.sec import SecEdgarProvider, sec_edgar
from app.models import Company, ExtractionJob, Filing

PERIODIC = ("10-K", "10-Q")
CHECK_MAX_AGE = 24 * 3600
SNAPSHOT_TASK = "_snapshot"
RETRY_AFTER_FAILURE = timedelta(hours=1)


# ---------------------------------------------------------------- 快照

def versions_signature() -> str:
    from app.extraction.tasks import PROMPT_VERSIONS
    return hashlib.sha256(json.dumps(PROMPT_VERSIONS, sort_keys=True).encode()).hexdigest()[:16]


def latest_periodic(session: Session, company: Company) -> Filing | None:
    return session.execute(select(Filing).where(Filing.company_id == company.id, Filing.form.in_(PERIODIC))
                           .order_by(Filing.filing_date.desc(), Filing.id.desc()).limit(1)).scalar_one_or_none()


def snapshot(session: Session, company: Company) -> ExtractionJob | None:
    return session.execute(
        select(ExtractionJob).join(Filing, Filing.id == ExtractionJob.filing_id)
        .where(ExtractionJob.company_id == company.id, ExtractionJob.task == SNAPSHOT_TASK)
        .order_by(Filing.filing_date.desc(), ExtractionJob.id.desc()).limit(1)).scalar_one_or_none()


def snapshot_current(session: Session, company: Company) -> bool:
    """上次完整抽取时的最新申报和 prompt 版本都没变。"""
    snap, latest = snapshot(session, company), latest_periodic(session, company)
    return (snap is not None and latest is not None and snap.filing_id == latest.id
            and snap.prompt_version == versions_signature())


def write_snapshot(session: Session, company: Company) -> None:
    latest = latest_periodic(session, company)
    if latest is None:
        return
    job = session.execute(select(ExtractionJob).where(
        ExtractionJob.company_id == company.id, ExtractionJob.filing_id == latest.id,
        ExtractionJob.task == SNAPSHOT_TASK)).scalar_one_or_none()
    if job is None:
        job = ExtractionJob(company_id=company.id, filing_id=latest.id, task=SNAPSHOT_TASK, llm_calls=0)
        session.add(job)
    job.status, job.prompt_version, job.error = "done", versions_signature(), None
    job.note = "整家公司抽取完成时的最新 10-K / 10-Q；没有新申报时不再重跑"
    session.commit()


# ---------------------------------------------------------------- 检查

@dataclass
class UpdateCheck:
    new_filings: list[dict[str, Any]] = field(default_factory=list)
    run_extract: bool = False
    reason: str = ""

    @property
    def needed(self) -> bool:
        return bool(self.new_filings) or self.run_extract


def check_updates(session: Session, company: Company, *, edgar: SecEdgarProvider = sec_edgar,
                  max_age: float = CHECK_MAX_AGE) -> UpdateCheck:
    have = set(session.scalars(select(Filing.accession_number).where(Filing.company_id == company.id)))
    new = [f for f in edgar.list_filings(company.cik, forms=PERIODIC, max_age_seconds=max_age)
           if f.accession_number not in have]
    out = UpdateCheck(new_filings=[{"form": f.form, "filing_date": f.filing_date.isoformat(),
                                    "accession": f.accession_number} for f in new])
    extracted = session.execute(select(ExtractionJob.id).where(ExtractionJob.company_id == company.id)
                                .limit(1)).first() is not None
    if extracted:
        snap, latest = snapshot(session, company), latest_periodic(session, company)
        # 新申报已入库（例如上次更新到一半被限流）但抽取还没跟上，也要接着跑；
        # 只是 prompt 版本变了不自动重跑（那是开发改动，手动运行）
        behind = snap is not None and latest is not None and snap.filing_id != latest.id
        out.run_extract = bool(new) or behind
    out.reason = ("有新申报" if new else "新申报的抽取未完成" if out.run_extract else "没有新申报")
    return out


# ---------------------------------------------------------------- 后台更新

_STATE: dict[str, dict[str, Any]] = {}
_LOCK = threading.Lock()

EXTRACT_EXIT = {0: "已更新", 1: "已更新，部分抽取任务失败", 2: "Claude 订阅额度用尽或被限流，已暂停，恢复后会继续",
                3: "无法调用 Claude（CLI 未登录订阅账号）"}


def _run(ticker: str, run_extract: bool, process: bool = True) -> None:
    from app.db import SessionLocal
    from app.pipeline import extract
    from app.pipeline.run import process_company

    try:
        if process:
            with SessionLocal() as session:
                process_company(session, ticker)
        code = extract.run([ticker], dry_run=False) if run_extract else 0
        status = "done" if code in (0, 1) else "failed"
        _STATE[ticker].update(status=status, message=EXTRACT_EXIT.get(code, f"抽取退出码 {code}"),
                              finished_at=datetime.now(UTC).isoformat())
    except Exception as e:  # noqa: BLE001 — 原因显示给用户
        _STATE[ticker].update(status="failed", message=getattr(e, "reason", None) or str(e),
                              finished_at=datetime.now(UTC).isoformat())


def ensure_fresh(session: Session, company: Company, *, start: Any = None) -> dict[str, Any]:
    """打开公司页时调用。返回 {status: up_to_date | updating | done | failed | check_failed, ...}。"""
    t = (company.ticker or company.cik).upper()
    with _LOCK:
        st = _STATE.get(t)
        if st and st["status"] == "updating":
            return {"ticker": t, **st}
        if st and st["status"] == "failed" and st.get("finished_at") and \
                datetime.now(UTC) - datetime.fromisoformat(st["finished_at"]) < RETRY_AFTER_FAILURE:
            return {"ticker": t, **st}
        try:
            chk = check_updates(session, company)
        except Exception as e:  # noqa: BLE001 — 网络问题不影响加载上次的内容
            return {"ticker": t, "status": "check_failed", "message": getattr(e, "reason", None) or str(e),
                    "new_filings": []}
        if not chk.needed:
            _STATE.pop(t, None)
            return {"ticker": t, "status": "up_to_date", "message": chk.reason, "new_filings": []}
        _STATE[t] = {"status": "updating", "message": chk.reason, "new_filings": chk.new_filings,
                     "run_extract": chk.run_extract, "started_at": datetime.now(UTC).isoformat()}
        (start or (lambda: threading.Thread(target=_run, args=(t, chk.run_extract), daemon=True).start()))()
        return {"ticker": t, **_STATE[t]}


def update_status(ticker: str) -> dict[str, Any]:
    t = ticker.upper()
    return {"ticker": t, **_STATE.get(t, {"status": "idle", "message": None, "new_filings": []})}


def start_extract(company: Company, *, start: Any = None) -> dict[str, Any]:
    """页面上的「AI 抽取」按钮（分发给朋友，用户 2026-12-15）：后台运行 LLM 抽取，进度用 update_status 查询。
    AI 未就绪时抛 LLMNotReady（不启动线程）；已在运行时直接返回当前状态。"""
    from app.llm.access import ai_status, require_ready

    t = (company.ticker or company.cik).upper()
    with _LOCK:
        st = _STATE.get(t)
        if st and st["status"] == "updating":
            return {"ticker": t, **st}
        require_ready(ai_status(force=True))
        _STATE[t] = {"status": "updating", "message": "正在用 AI 整理申报文本", "new_filings": [],
                     "run_extract": True, "started_at": datetime.now(UTC).isoformat()}
        (start or (lambda: threading.Thread(target=_run, args=(t, True, False), daemon=True).start()))()
        return {"ticker": t, **_STATE[t]}
