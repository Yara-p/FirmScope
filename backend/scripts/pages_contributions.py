"""Same-period, same-dimension US GAAP amounts from the issuer's inline 10-K."""
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

AXES = {"us-gaap:StatementBusinessSegmentsAxis": "segment", "srt:ProductOrServiceAxis": "product"}
FIELDS = {
    "revenue": ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"),
    "operating": ("OperatingIncomeLoss",),
    "gross": ("GrossProfit",),
    "cost": ("CostOfRevenue", "CostOfGoodsAndServicesSold"),
}
CONCEPTS = {"us-gaap:" + concept for names in FIELDS.values() for concept in names}


def dimensions(ctx):
    if any(True for _ in ctx.iter("xbrldi:typedmember", "xbrli:scenario")):
        return None
    members = [(m.get("dimension"), m.text_content().strip()) for m in ctx.iter("xbrldi:explicitmember")]
    if not members:
        return ("company", "")
    if members == [("srt:ConsolidationItemsAxis", "us-gaap:CorporateNonSegmentMember")]:
        return ("segment", members[0][1])
    # Some segment disclosures also carry the standard operating-segments qualifier.
    members = [p for p in members if p != ("srt:ConsolidationItemsAxis", "us-gaap:OperatingSegmentsMember")]
    if len(members) == 1 and members[0][0] in AXES:
        return AXES[members[0][0]], members[0][1]
    return None


def amount(fact):
    text = fact.text_content().strip().replace(",", "")
    if not re.fullmatch(r"\d+(?:\.\d+)?", text) or fact.get("sign", "") not in ("", "-"):
        return None
    try:
        scale = int(fact.get("scale", "0"))
        if -6 <= scale <= 12:
            return float(Decimal(fact.get("sign", "") + text).scaleb(scale))
    except (ValueError, InvalidOperation):
        pass
    return None


def label(member):
    raw = re.sub(r"(?:Segment|ProductLine)?Member$", "", member.split(":")[-1])
    names = {"CorporateNon": "Other and unallocated", "FootjoyGolfWear": "FootJoy golf wear",
             "ServiceOther": "Services and other", "Advertisingsales": "Advertising sales",
             "CommercialSmallandMediumBusiness": "Small and medium businesses", "IPhone": "iPhone", "IPad": "iPad", "Product": "Products", "Service": "Services",
             "AmazonWebServices": "Amazon Web Services", "AllOtherSegments": "All other segments"}
    pretty = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", raw)
    return names.get(raw, pretty.replace(" And ", " and ").replace(" Of ", " of "))


def value(facts, field):
    for concept in FIELDS[field]:
        vals = facts.get("us-gaap:" + concept)
        if vals:
            return next(iter(vals)) if len(vals) == 1 else None


# Exclude nested product subtotals in these issuers' disclosures. The remaining
# lines must still reconcile independently to the current consolidated figure.
SUBTOTALS = {
    "0001091667": {"chtr:ResidentialProductLineMember", "chtr:CommercialProductLineMember",
                   "chtr:ConnectivityMember"},
    "0001045810": {"nvda:ComputeMember", "nvda:NetworkingMember"},
    "0001318605": {"tsla:SalesAndServicesMember", "tsla:AutomotiveSalesMember",
                   "tsla:AutomotiveRegulatoryCreditsMember", "tsla:AutomotiveLeasingMember",
                   "tsla:EnergyGenerationAndStorageSalesMember", "tsla:EnergyGenerationAndStorageLeasingMember"},
}


def summarize(period, facts, cik):
    company = facts.get(("company", ""), {})
    sales = value(company, "revenue")
    if not sales or sales <= 0:
        return []
    groups = []
    for axis in ("segment", "product"):
        items = []
        for (dimension, member), row in facts.items():
            if dimension != axis or (axis == "product" and member in SUBTOTALS.get(cik, ())):
                continue
            rev = value(row, "revenue")
            if rev is None or rev < 0:
                continue
            gross, cost = value(row, "gross"), value(row, "cost")
            if gross is None and cost is not None and cost >= 0:
                gross = rev - cost
            items.append(dict(member=member, name=label(member), revenue=rev, operating=value(row, "operating"),
                              gross=gross, derived=value(row, "gross") is None))
        for measure in ("operating", "gross", "revenue"):
            total = value(company, measure)
            rows = [x for x in items if x[measure] is not None]
            if total is None or len(rows) < 2:
                continue
            # Never mix subtotals with their own children. Only a small revenue
            # reconciliation (e.g. Alphabet hedging gains) is acceptable.
            gap = sales - sum(x["revenue"] for x in rows)
            if abs(gap) > sales * (.01 if axis == "segment" and measure == "operating" else .001):
                continue
            residual = total - sum(x[measure] for x in rows)
            if measure == "gross" and abs(residual) > max(1, abs(total) * .001):
                continue
            result = []
            for x in sorted(rows, key=lambda x: -x["revenue"]):
                item = dict(name=x["name"], member=x["member"], revenue=x["revenue"])
                if measure != "revenue":
                    item.update(profit=x[measure])
                    if measure == "gross" and x["derived"]:
                        item["derived"] = True
                result.append(item)
            groups.append(dict(axis=axis, end=period, measure=measure, sales=sales, total=total, rows=result))
            break
    return groups


def contributions(root, cik, filed):
    usd = {unit.get("id") for unit in root.iter("xbrli:unit")
           if [m.text_content().strip() for m in unit.iter("xbrli:measure")] == ["iso4217:USD"]}
    contexts = {}
    for ctx in root.iter("xbrli:context"):
        identifier = ctx.findtext(".//xbrli:identifier", "").strip()
        if not identifier.isdigit() or int(identifier) != int(cik):
            continue
        try:
            start = date.fromisoformat(ctx.findtext(".//xbrli:startdate", ""))
            end = date.fromisoformat(ctx.findtext(".//xbrli:enddate", ""))
        except ValueError:
            continue
        if not (345 <= (end-start).days <= 378 and 0 <= (date.fromisoformat(filed)-end).days < 300):
            continue
        dims = dimensions(ctx)
        if dims:
            contexts[ctx.get("id")] = ((end, start), dims)
    periods = defaultdict(lambda: defaultdict(lambda: defaultdict(set)))
    for fact in root.iter("ix:nonfraction"):
        if fact.get("unitref") not in usd or fact.get("name") not in CONCEPTS:
            continue
        key = contexts.get(fact.get("contextref"))
        if key:
            number = amount(fact)
            if number is not None and abs(number) < 1e16:
                periods[key[0]][key[1]][fact.get("name")].add(number)
    if not periods:
        return []
    period = max(periods)
    return summarize(period[0].isoformat(), periods[period], cik)
