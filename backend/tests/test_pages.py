"""The static site must be reproducible without a personal database or providers."""
import json

import pytest

from scripts.build_pages import TICKERS, snapshot
from scripts.pages_catalog import report_for


@pytest.mark.parametrize("ticker", TICKERS)
def test_snapshot_uses_public_inputs_only(ticker, monkeypatch):
    from app.analysis import company_info

    def unexpected(*args, **kwargs):
        pytest.fail("A public report tried to use an external provider")

    monkeypatch.setattr(company_info, "_valuation_cards", unexpected)
    monkeypatch.setattr(company_info, "_check_index", unexpected)
    data = snapshot(ticker)
    assert data["company"]["ticker"] == ticker
    assert data["financials"]["years"][-1] == data["latest_fiscal_year"]
    assert all(card["period_type"] == "FY" for card in data["cards"])
    assert data["red_flags"] and all(f["source"] == "sec_xbrl" for f in data["red_flags"])
    assert all(s["url"].startswith("https://www.sec.gov/Archives/") for s in data["sources"].values())
    assert data["filings"][0]["filing_date"] == data["through"]
    assert len(data["filings"]) <= 24
    json.dumps(data, allow_nan=False)


def test_directory_only_without_periodic_filings():
    assert report_for({"cik": 1, "facts": {}}) == {}


def test_profile_fields_and_document_links():
    from scripts.pages_profiles import enrich

    issuer = {"sic": "1234", "addresses": {"business": {"city": "Test City", "street1": "excluded"}},
              "filings": {"recent": {
                  "form": ["10-Q", "10-K", "8-K"], "filingDate": ["2026-03-09", "2026-01-01", "2026-03-15"],
                  "primaryDocument": ["release.htm", "../unknown.htm", "ignored.xml"],
                  "accessionNumber": [f"0000000001-26-00000{i}" for i in range(3)],
              }}}
    report = {}
    profile = enrich("0000000001", issuer, report)
    assert profile["location"] == "Test City" and "excluded" not in json.dumps(profile)
    assert report["through"] == "2026-03-09"
    assert len(report["filings"]) == 2
    assert report["filings"][0]["document"].endswith("/release.htm")
    assert "document" not in report["filings"][1]
    assert report["filings"][1]["url"].endswith("-index.htm")


@pytest.mark.parametrize("form", ["20-F", "10-K/A", "10-Q/A", "8-K", "6-K", "DEF 14A"])
def test_skip_other_forms(form):
    rows = [{"form": form, "filed": "2025-03-01", "accn": "0000000001-25-000001"}]
    report = report_for({"cik": 1, "facts": {"ifrs-full": {"Revenue": {"units": {"EUR": rows}}}}})
    assert report == {}


def test_extract_only_correct_section_and_current_accession():
    from scripts.pages_narratives import extract, current

    text = b"""<div>Item 1. Business</div><p>We manufacture industrial equipment and sell it to customers worldwide.</p>
        <div>Item 1A. Risk Factors</div><p>We rely on one supplier for all components produced at this facility.</p>
        <p>Item 2. Management's Discussion and Analysis</p><p>Net sales increased by $25 million following the launch.</p>
        <p>Item 3. Market risk</p><p>Net income decreased by $60 million following an unrelated event.</p>"""
    assert extract(text, "10-K") == {"intro": ["We manufacture industrial equipment and sell it to customers worldwide."]}
    assert set(extract(text, "10-Q")) == {"sales"}
    assert not extract(text, "8-K")
    assert not current({"filings": [{"form":"10-K", "accession_number":"new"}]}, {"10-K":{"accession":"old"}})


def test_operating_contributions_keep_losses_and_ignore_other_contexts():
    from scripts.pages_contributions import contributions
    from lxml import html

    xml = '<xbrli:unit id="usd"><xbrli:measure>iso4217:USD</xbrli:measure></xbrli:unit>'
    for name, sales, profit in [("Company", 100, 20), ("Cloud", 80, 35), ("Devices", 20, -10), ("Quarter", 75, 8)]:
        member = "" if name == "Company" else (
            '<xbrldi:explicitmember dimension="srt:ConsolidationItemsAxis">us-gaap:OperatingSegmentsMember</xbrldi:explicitmember>'
            f'<xbrldi:explicitmember dimension="us-gaap:StatementBusinessSegmentsAxis">ex:{name}Member</xbrldi:explicitmember>')
        start = "2025-10-01" if name == "Quarter" else "2025-01-01"
        xml += f"""<xbrli:context id="{name}"><xbrli:identifier>0000000001</xbrli:identifier>{member}
          <xbrli:startdate>{start}</xbrli:startdate><xbrli:enddate>2025-12-31</xbrli:enddate></xbrli:context>"""
        for tag, val in [("Revenues", sales), ("OperatingIncomeLoss", profit)]:
            sign = 'sign="-"' if val < 0 else ""
            xml += f"""<ix:nonfraction contextref="{name}" unitref="usd" name="us-gaap:{tag}"
                       scale="6" {sign}>{abs(val)}</ix:nonfraction>"""
    root = html.fromstring(xml)
    group, = contributions(root, "0000000001", "2026-02-01")
    assert group["measure"] == "operating" and group["total"] == 20_000_000
    assert [x["profit"] for x in group["rows"]] == [35_000_000, -10_000_000]
    other = xml.replace("ex:DevicesMember", "us-gaap:CorporateNonSegmentMember").replace(
        'dimension="us-gaap:StatementBusinessSegmentsAxis">us-gaap:CorporateNonSegmentMember',
        'dimension="srt:ConsolidationItemsAxis">us-gaap:CorporateNonSegmentMember').replace(
        '<xbrldi:explicitmember dimension="srt:ConsolidationItemsAxis">us-gaap:OperatingSegmentsMember</xbrldi:explicitmember>', '')
    group, = contributions(html.fromstring(other), "0000000001", "2026-02-01")
    assert group["rows"][1]["name"] == "Other and unallocated"
    assert group["rows"][1]["profit"] == -10_000_000
    assert not contributions(root, "0000000002", "2026-02-01")
    assert not contributions(html.fromstring(xml.replace("iso4217:USD", "iso4217:EUR")), "1", "2026-02-01")


def test_product_costs_require_reconciliation():
    from scripts.pages_contributions import summarize

    def values(sales, cost):
        return {"us-gaap:Revenues": {sales}, "us-gaap:CostOfRevenue": {cost}}

    facts = {("company", ""): {**values(100, 60), "us-gaap:GrossProfit": {40}},
             ("product", "a"): values(60, 45), ("product", "b"): values(40, 15)}
    group, = summarize("2025-12-31", facts, "1")
    assert group["measure"] == "gross"
    assert [x["profit"] for x in group["rows"]] == [15, 25]
    assert all(x["derived"] for x in group["rows"])
    facts["product", "a"] = values(60, 30)
    assert summarize("2025-12-31", facts, "1")[0]["measure"] == "revenue"
    facts["product", "subtotal"] = values(100, 60)
    assert not summarize("2025-12-31", facts, "1")


def test_recognition_and_risk_evidence_are_separate():
    from scripts.pages_narratives import extract

    doc = b"""<p>Item 1. Business</p><p>We provide software to small businesses worldwide.</p>
        <p>Item 1A. Risk Factors</p><p>Our reliance on a single supplier could disrupt operations.</p>
        <p>Item 1B. Staff Comments</p><p>Our customers could suffer from a fictional event.</p>
        <ix:nonnumeric name="us-gaap:RevenueRecognitionPolicyTextBlock">
        <p>Subscription revenue is recognized ratably over the service period.</p></ix:nonnumeric>"""
    result = extract(doc, "10-K")
    assert len(result["risks"]) == 1 and "supplier" in result["risks"][0]
    assert "ratably" in result["recognition"][0]


def test_unfeatured_issuer_combined_items_and_quarter_only_business():
    from scripts.pages_narratives import extract

    business = b"""<p>Items 1 and 2. Business and Properties</p>
      <p>We operate on a fiscal calendar ending on the last Sunday each year.</p>
      <p>We are a specialty retailer of outdoor equipment for families.</p>
      <p>Our customers include children and adults in local communities.</p>
      <p>We generate revenue through sales of sporting goods at our stores.</p>
      <p>Item 1A. Risk Factors</p>"""
    result = extract(business, "10-K")
    assert "retailer" in result["intro"][0]
    assert "children" in result["customers"][0]
    assert "sporting goods" in result["revenue_model"][0]
    quarter = b"""<p>Item 2. Management's Discussion</p>
      <p>We provide subscription services to independent automobile dealers.</p>
      <p>Our customers include small dealerships throughout the Midwest.</p><p>Item 3. Market Risk</p>"""
    extracted = extract(quarter, "10-Q")
    assert "automobile" in extracted["intro"][0] and "customers" in extracted


def test_primary_document_with_dots_is_allowed_but_no_path_traversal():
    from scripts.pages_profiles import enrich

    files = {"form": ["10-K", "10-Q"], "filingDate": ["2026-01-01", "2026-04-01"],
             "primaryDocument": ["issuer_12.31.25.htm","../wrong.htm"],
             "accessionNumber": ["0000000001-26-000001","0000000001-26-000002"]}
    report = {}
    enrich("0000000001", {"filings":{"recent":files}}, report)
    assert "document" not in report["filings"][0]
    assert report["filings"][1]["document"].endswith("/issuer_12.31.25.htm")


def test_item_1a_risk_context_stops_before_the_next_heading(monkeypatch):
    from types import SimpleNamespace
    from scripts.pages_narratives import risk_excerpts
    from app.pipeline import filing_text

    heading = "Concentration at one facility exposes us to production disruptions."
    detail = "Our single plant supplies most of our customers in the region."
    example = "For example, all our gloves come from the same facility."
    other = "We may experience higher costs when refinancing our debt."
    paragraphs = [dict(n=i, text=text, bold=bold) for i, (text, bold) in enumerate([
        (heading, True), (detail, False), (example, False),
        (other, True), ("Our debt has a floating rate linked to the benchmark.", False)], 1)]
    monkeypatch.setattr(filing_text, "parse_sections",
                        lambda *_: [SimpleNamespace(item="1A", paragraphs=paragraphs)])
    assert risk_excerpts(b"document", [heading, "Unrelated risk"]) == {heading: [detail, example]}


def test_context_keeps_business_description_and_management_explanations_separate():
    from scripts.pages_narratives import research_context
    customer = "Our target market is independent retailers who sell equipment to industrial buyers."
    driver = "The decline in cash provided by operating activities was primarily driven by higher inventory."
    unrelated = "The increase in sales was primarily driven by an acquisition in the next section."
    context = research_context([customer], ["Item 7. Management discussion", driver,
                                           "Item 8. Financial statements", unrelated])
    assert context["business"] == [customer]
    assert context["discussion"] == [driver]
