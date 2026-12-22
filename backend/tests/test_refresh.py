"""已入库公司的增量更新：没有新的 10-K / 10-Q 时什么都不重跑；有新申报才后台更新（用户 2026-12-04）。

申报列表用 tests/fixtures/stage3 里的真实 SEC 申报元数据（accession、日期），不含财务数字；SEC 请求用假的 provider 代替。
"""

from datetime import date

import pytest

from app.data_sources.base import FilingRef
from app.models import ExtractionJob, Filing, FilingSection
from app.pipeline import refresh
from app.pipeline.refresh import (
    SNAPSHOT_TASK,
    check_updates,
    ensure_fresh,
    snapshot_current,
    write_snapshot,
)
from tests.stage3_data import load, raw


class FakeEdgar:
    def __init__(self, refs: list[FilingRef]):
        self.refs = refs
        self.calls: list[float | None] = []

    def list_filings(self, cik, forms=(), *, max_age_seconds=None):
        self.calls.append(max_age_seconds)
        return [r for r in self.refs if r.form in forms]


def _refs(ticker: str) -> list[FilingRef]:
    return [FilingRef(f["accession_number"], f["form"], date.fromisoformat(f["filing_date"]),
                      date.fromisoformat(f["report_date"]) if f["report_date"] else None, f["primary_document"], f["url"])
            for f in raw(ticker)["filings"]]


def _drop(db, f: Filing) -> None:
    db.query(FilingSection).filter_by(filing_id=f.id).delete()
    db.delete(f)
    db.commit()


@pytest.fixture(autouse=True)
def clean_state():
    refresh._STATE.clear()
    yield
    refresh._STATE.clear()


def test_no_new_filings_means_nothing_runs(db_session, monkeypatch):
    c, filings, _ = load(db_session, "MSFT")
    edgar = FakeEdgar(_refs("MSFT"))
    chk = check_updates(db_session, c, edgar=edgar)
    assert chk.new_filings == [] and not chk.needed
    assert edgar.calls == [refresh.CHECK_MAX_AGE]          # SEC 申报列表最多每天请求一次

    monkeypatch.setattr(refresh, "check_updates", lambda s, co: check_updates(s, co, edgar=edgar))
    started = []
    out = ensure_fresh(db_session, c, start=lambda: started.append(1))
    assert out["status"] == "up_to_date" and started == []


def test_new_filing_triggers_update_and_extract_only_if_extracted_before(db_session, monkeypatch):
    c, filings, _ = load(db_session, "MSFT")
    latest_q = next(f for f in filings if f.form == "10-Q")
    _drop(db_session, latest_q)                            # 库里还没有最新的 10-Q
    edgar = FakeEdgar(_refs("MSFT"))
    chk = check_updates(db_session, c, edgar=edgar)
    assert [f["form"] for f in chk.new_filings] == ["10-Q"] and not chk.run_extract

    db_session.add(ExtractionJob(company_id=c.id, filing_id=filings[0].id, task="summarize_mdna", status="done"))
    db_session.commit()
    assert check_updates(db_session, c, edgar=edgar).run_extract

    monkeypatch.setattr(refresh, "check_updates", lambda s, co: check_updates(s, co, edgar=edgar))
    started = []
    out = ensure_fresh(db_session, c, start=lambda: started.append(1))
    assert out["status"] == "updating" and started == [1]
    # 更新进行中再打开页面：不重复启动
    assert ensure_fresh(db_session, c, start=lambda: started.append(1))["status"] == "updating" and started == [1]


def test_snapshot_skips_until_a_newer_filing_arrives(db_session):
    c, filings, _ = load(db_session, "MSFT")
    newest = max(filings, key=lambda f: f.filing_date)
    _drop(db_session, newest)
    write_snapshot(db_session, c)
    assert snapshot_current(db_session, c)
    snap = db_session.query(ExtractionJob).filter_by(task=SNAPSHOT_TASK).one()
    assert snap.filing_id == max((f for f in filings if f is not newest), key=lambda f: f.filing_date).id

    # 新申报已入库（例如上次更新被限流打断），快照落后 → 不是最新，打开页面会接着跑抽取
    ref = next(r for r in _refs("MSFT") if r.accession_number == newest.accession_number)
    db_session.add(Filing(company_id=c.id, accession_number=ref.accession_number, form=ref.form,
                          filing_date=ref.filing_date, report_date=ref.report_date, url=ref.url))
    db_session.commit()
    assert not snapshot_current(db_session, c)
    chk = check_updates(db_session, c, edgar=FakeEdgar(_refs("MSFT")))
    assert chk.new_filings == [] and chk.run_extract
