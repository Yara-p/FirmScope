"""文本类红旗：审计师（dei + 8-K Item 4.01）、going concern 关键词。"""

from app.analysis.red_flags import ALERT, OK, UNAVAILABLE
from app.analysis.text_flags import auditor_change, going_concern
from app.models import FilingCheck
from tests.stage3_data import load


def _checks(db, filings, names, eight_k=None, gc=None):
    for f, n in zip(filings, names):
        db.add(FilingCheck(filing_id=f.id, auditor_name=n, auditor_8k=eight_k if f is filings[0] else [],
                           going_concern=gc if f is filings[0] else []))
    db.commit()


def test_not_extracted_is_unavailable(db_session):
    c, _, _ = load(db_session, "MSFT")
    for fn in (auditor_change, going_concern):
        r = fn(db_session, c, 2026)
        assert r.status == UNAVAILABLE and "尚未抽取" in r.summary


def test_auditor_same_vs_changed(db_session):
    c, filings, _ = load(db_session, "MSFT")
    tenks = [f for f in filings if f.form == "10-K"]
    _checks(db_session, tenks, ["Firm A LLP", "FIRM A, LLP"], eight_k=[])
    assert auditor_change(db_session, c, 2026).status == OK          # 名称写法不同但是同一家
    for row in db_session.query(FilingCheck):
        if row.filing_id == tenks[1].id:
            row.auditor_name = "Firm B LLP"
    db_session.commit()
    assert auditor_change(db_session, c, 2026).status == ALERT


def test_8k_item_401_alerts(db_session):
    c, filings, _ = load(db_session, "AAPL")
    tenks = [f for f in filings if f.form == "10-K"]
    _checks(db_session, tenks, ["Firm A LLP", "Firm A LLP"],
            eight_k=[{"accession": "x", "form": "8-K", "filing_date": "2026-01-01", "items": "4.01,9.01", "url": "u"}])
    r = auditor_change(db_session, c, 2026)
    assert r.status == ALERT and any(x["item_label"] == "8-K Item 4.01" for x in r.citations)


def test_going_concern(db_session):
    c, filings, _ = load(db_session, "MSFT")
    tenks = [f for f in filings if f.form == "10-K"]
    _checks(db_session, tenks, ["A", "A"], eight_k=[], gc=[])
    assert going_concern(db_session, c, 2026).status == OK
    db_session.query(FilingCheck).filter(FilingCheck.filing_id == tenks[0].id).update(
        {"going_concern": [{"accession": tenks[0].accession_number, "item_label": "Item 8", "paragraph": 1}]})
    db_session.commit()
    assert going_concern(db_session, c, 2026).status == ALERT
