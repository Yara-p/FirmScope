import gzip
import json
from datetime import date

import pytest
from scripts import pages_market, refresh_pages

ISSUER = ["EX", "Example Corporation /DE/", "0000000123", 2]
HOLDING = """<invstOrSec><name>EXAMPLE CORP.</name><assetCat>EC</assetCat><balance>50</balance>
<valUSD>625</valUSD><units>NS</units><curCd>USD</curCd><invCountry>US</invCountry>
<payoffProfile>Long</payoffProfile><isRestrictedSec>N</isRestrictedSec><fairValLevel>1</fairValLevel>
</invstOrSec>"""
DOC = f"""<root xmlns="urn:fund"><genInfo><regCik>0000036405</regCik><seriesId>S000002848</seriesId>
<repPdDate>2026-09-30</repPdDate></genInfo>{HOLDING}</root>"""
TODAY = date(2026, 12, 20)


def test_matched_equity_and_ambiguous_share_classes():
    match = pages_market.match_holdings
    assert match(DOC, [ISSUER], TODAY)["prices"] == {"EX": ["0000000123", 12.5]}
    assert not match(DOC, [ISSUER, ["EX-B", "Other", ISSUER[2], 2]], TODAY)["prices"]
    assert not match(DOC, [ISSUER, ["Y", ISSUER[1], "0000000124", 2]], TODAY)["prices"]
    assert not match(DOC.replace(HOLDING, HOLDING * 2), [ISSUER], TODAY)["prices"]
    assert match(DOC.replace("S000002848", "S000002849"), [ISSUER], TODAY) is None
    assert match(DOC, [ISSUER], date(2027, 5, 1)) is None
    assert match(DOC, [ISSUER], date(2026, 1, 1)) is None


@pytest.mark.parametrize("old,new", [("USD<", "EUR<"), ("NS<", "PR<"), ("50<", "0<"), ("Long", "Short"),
                                     ("EC<", "DB<"), ("Level>1", "Level>3"), ("625", "-625")])
def test_ignore_ineligible_holdings(old, new):
    assert not pages_market.match_holdings(DOC.replace(old, new), [ISSUER], TODAY)["prices"]


def test_coverage_guard():
    old = dict(entries=[ISSUER], through="2026-12-22", reports=1)
    refresh_pages.check_coverage(old, old)
    for changes in [dict(entries=[]), dict(through="2026-12-21"), dict(reports=0)]:
        with pytest.raises(ValueError):
            refresh_pages.check_coverage(old, {**old, **changes})


def test_restore_separates_details_for_accession_validation(tmp_path, monkeypatch):
    target = tmp_path / "catalog"
    monkeypatch.setattr(refresh_pages, "CATALOG", target)
    (tmp_path / "reports").mkdir()
    filename = ISSUER[2] + ".bin"
    refresh_pages.store_report(tmp_path / "reports" / filename, {"cards": [], "detail": {"accession": "old"}})
    refresh_pages.restore(tmp_path, dict(entries=[ISSUER]))
    assert json.loads((target / "details.json").read_bytes())[ISSUER[2]] == {"accession": "old"}
    assert json.loads(gzip.decompress((target / "reports" / filename).read_bytes())) == {"cards": []}

def test_history_uses_only_the_designated_trust():
    doc = DOC.replace("0000036405", "0000884394").replace("<seriesId>S000002848</seriesId>", "")
    match = pages_market.match_holdings
    assert match(doc, [ISSUER], TODAY) is None
    assert match(doc, [ISSUER], TODAY, historical=True)["prices"]["EX"][1] == 12.5
    assert match(DOC, [ISSUER], TODAY, historical=True) is None


def test_only_consolidated_usd_extensions_for_matching_issuer_and_date():
    from scripts.pages_extensions import balances
    xml = b"""<x:xbrl xmlns:x="http://www.xbrl.org/2003/instance" xmlns:tsla="http://www.tesla.com/20251231">
        <x:unit id="usd"><x:measure>iso4217:USD</x:measure></x:unit>
        <x:context id="one"><x:entity><x:identifier>0001318605</x:identifier></x:entity>
        <x:period><x:instant>2025-12-31</x:instant></x:period></x:context>
        <tsla:LongTermDebtAndFinanceLeasesCurrent unitRef="usd" contextRef="one">2</tsla:LongTermDebtAndFinanceLeasesCurrent>
        <tsla:LongTermDebtAndFinanceLeasesNoncurrent unitRef="usd" contextRef="one">3</tsla:LongTermDebtAndFinanceLeasesNoncurrent>
        </x:xbrl>"""
    assert sum(balances(xml, "0001318605", "2025-12-31").values()) == 5
    for before, after in [(b"</x:entity>", b"<x:segment/></x:entity>"), (b"USD", b"EUR"),
                          (b"2025-12-31", b"2024-12-31"), (b"0001318605", b"0000000123"),
                          (b"LeasesCurrent", b"OtherLiabilities")]:
        assert not balances(xml.replace(before, after), "0001318605", "2025-12-31")

def test_current_filings_skip_seen_and_upgrade_to_statements(tmp_path, monkeypatch):
    monkeypatch.setattr(refresh_pages, "CATALOG", tmp_path)
    (tmp_path / "reports").mkdir()
    identifiers = ["0000000001", "0000000002", "0000000003"]
    directory = {"entries": [["EX", "Example", cik, 2] for cik in identifiers]}
    for cik in identifiers:
        refresh_pages.store_report(tmp_path / "reports" / (cik + ".bin"),
                                   {"filings": [{"accession_number": "0000000003-26-000001"}]})

    class Feed:
        def get_bytes(self, url, **kwargs):
            return b"""<feed xmlns="http://www.w3.org/2005/Atom">
                <entry><title>8-K - Test (0000000001) (Filer)</title><id>0000000001-26-000001</id></entry>
                <entry><title>8-K - Test (0000000002) (Filer)</title><id>0000000002-26-000001</id></entry>
                <entry><title>10-Q/A - Test (0000000002) (Filer)</title><id>0000000002-26-000002</id></entry>
                <entry><title>8-K - Test (0000000003) (Filer)</title><id>0000000003-26-000001</id></entry>
                </feed>"""
    monkeypatch.setattr(refresh_pages, "get_sec_client", Feed)
    assert refresh_pages.recent_issuers(directory, intraday=True) == {identifiers[0]: False, identifiers[1]: True}


def test_daily_processes_every_detected_issuer(tmp_path, monkeypatch):
    monkeypatch.setattr(refresh_pages, "CATALOG", tmp_path)
    events = {str(i).zfill(10): i % 2 == 0 for i in range(180)}
    monkeypatch.setattr(refresh_pages, "recent_issuers", lambda *a, **kw: events.copy())
    visited = []
    monkeypatch.setattr(refresh_pages, "update_issuer", lambda d, cik, full: visited.append((cik, full)) or True)
    refresh_pages.daily({"profiles": {}, "entries": []})
    assert dict(visited) == events
