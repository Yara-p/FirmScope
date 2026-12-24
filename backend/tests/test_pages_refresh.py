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
