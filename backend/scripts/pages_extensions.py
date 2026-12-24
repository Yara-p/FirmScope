"""Reviewed issuer-specific 10-K line items missing from the SEC Company Facts feed."""
from dataclasses import replace
from decimal import Decimal

from lxml import etree

from app.pipeline.standardize import load_concepts
from app.pipeline.xbrl_segments import NS, fetch_xbrl_files

# CIK, taxonomy and concept must agree. Only map terms verified on a consolidated balance sheet.
ISSUERS = {
    "0001045810": ("nvda", "www.nvidia.com", {
        "cash_and_short_term_investments": ("us-gaap:CashAndCashEquivalentsAtCarryingValue",
                                            "nvda:MarketableSecuritiesAndEquitySecuritiesFVNI"),
    }),
    "0001318605": ("tsla", "www.tesla.com", {
        "long_term_debt_current": ("tsla:LongTermDebtAndFinanceLeasesCurrent",),
        "long_term_debt_noncurrent": ("tsla:LongTermDebtAndFinanceLeasesNoncurrent",),
    }),
}


def balances(xml, cik, date):
    prefix, domain, mapping = ISSUERS[cik]
    required = {name.split(":")[1] for fields in mapping.values() for name in fields
                if name.startswith(prefix + ":")}
    root = etree.fromstring(xml, parser=etree.XMLParser(resolve_entities=False, no_network=True))
    contexts = set()
    for ctx in root.findall("x:context", NS):
        if ctx.find(".//x:segment", NS) is not None or ctx.find("x:scenario", NS) is not None:
            continue
        if (ctx.findtext("x:entity/x:identifier", namespaces=NS) == cik and
                ctx.findtext("x:period/x:instant", namespaces=NS) == date):
            contexts.add(ctx.get("id"))
    units = {u.get("id") for u in root.findall("x:unit", NS)
             if len(u) == 1 and u.findtext("x:measure", namespaces=NS) == "iso4217:USD"}
    values = {}
    for el in root:
        if el.prefix != prefix or el.get("contextRef") not in contexts or el.get("unitRef") not in units:
            continue
        tag = etree.QName(el)
        if tag.localname not in required or tag.namespace != f"http://{domain}/{date.replace('-', '')}":
            continue
        value = Decimal(el.text)
        if not value.is_finite() or value < 0 or value != values.setdefault(tag.localname, value):
            return {}
    return values if set(values) == required else {}


def add_extensions(raw, annual):
    cik = str(raw["cik"]).zfill(10)
    if cik not in ISSUERS or not annual:
        return None
    prefix, _, mapping = ISSUERS[cik]
    acc = annual["accession_number"]
    rows = raw["facts"]["us-gaap"].get("Assets", {}).get("units", {}).get("USD", [])
    matches = [r for r in rows if r["accn"] == acc and r.get("fp") == "FY"]
    if not matches:
        return None
    template = max(matches, key=lambda r: r["end"])
    xml, _ = fetch_xbrl_files(cik, acc)
    if not xml:
        return None
    extracted = balances(xml, cik, template["end"])
    if not extracted:
        return None
    concepts = load_concepts().copy()
    for key, tags in mapping.items():
        concept = concepts[key]
        # Place the extension after standard tags but before any cash-only fallback.
        pos = concept.fallback_from if concept.fallback_from is not None else len(concept.candidates)
        concepts[key] = replace(concept, candidates=concept.candidates[:pos] + (tags,) + concept.candidates[pos:],
                                fallback_from=pos + 1 if concept.fallback_from is not None else None)
    raw["facts"][prefix] = {tag: {"units": {"USD": [dict(template, val=float(value))]}}
                            for tag, value in extracted.items()}
    return concepts
