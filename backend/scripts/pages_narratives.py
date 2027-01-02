"""Publish short, attributable excerpts from the issuer's own periodic reports."""
import gzip
import json
import re
from datetime import date
from pathlib import Path

from lxml import html

from app.data_sources.sec import filing_url, get_sec_client
from scripts.pages_catalog import FORMS
from scripts.pages_contributions import contributions

# Choose evidence by topic. The text is always taken verbatim from the section.
TOPICS = {
    "products": r"\b(products?|manufactur\w+|devices?|hardware|designs?|platforms?|medicines?|equipment|therapies|drugs?|vehicles?)\b",
    "services": r"\b(services?|solutions?|software|provides?)\b",
    "revenue_model": r"\b(revenues?|generate[sd]? income|subscriptions?|fees?|royalties|net sales|interest income|premiums?|rental income|sales of|commissions?|income from)\b",
    "customers": r"\b(customers?|clients?|consumers?|subscribers?|members?|patients?|tenants?|borrowers?|policyholders?|merchants?|end users?)\b",
    "channels": r"\b(distributors?|resellers?|retail stores?|direct sales|wholesalers?|sales channels?|dealers?|distribute[ds]?)\b",
    "moat": r"\b(competitive advantage\w*|differentiat\w+|strengths?|leadership|proprietary|competitive strengths?)\b",
    "growth_focus": r"\b(expand\w*|growth|investing|strategy|innovati\w+|investments? in)\b",
    "key_dependencies": r"\b(depend\w*|rel(?:y|ies|iance)|suppliers?|supply chain|raw materials|third parties)\b",
    "competition": r"\b(competition|competitors?|compete[sd]?)\b",
}
QUARTER = {
    "sales": r"\b(revenues?|net sales|total sales|net interest income)\b",
    "earnings": r"\b(gross (profit|margin)|operating (loss|income|margin)|net (income|loss)|profitability)\b",
    "operations": r"\b(demand|production|volumes?|capacity|shipments|customers|subscribers|capital expenditures)\b",
}
SKIP = re.compile(r"forward.looking|this (?:annual|quarterly) report|form 10-[kq]|incorporated by reference|"
                  r"table of contents|see (?:item|note|part)|the following table|refer to|as used in|"
                  r"read in conjunction|unless (?:otherwise|the context)|statements of operations|risk factors", re.I)


def paragraphs(root):
    tags = {"p", "div", "li", "h1", "h2", "h3", "h4", "td"}
    blocks = []
    for el in root.iter(*tags):
        if any(child.tag in tags for child in el.iterdescendants()):
            continue
        text = " ".join(el.text_content().split())
        if text:
            blocks.append(text)
    return blocks


def sentences(blocks):
    for paragraph in blocks:
        for text in re.split(r"(?<!\b[A-Z]\.[A-Z]\.)(?<!Inc\.)(?<!Corp\.)(?<=\.)\s+(?=[A-Z])", paragraph):
            text = text.lstrip("•▪●– ")
            if (42 <= len(text) <= 650 and text.endswith(".") and re.match(r'^[A-Z“"]', text)
                    and len(text.split()) >= 7 and not SKIP.search(text)):
                yield text


def section(blocks, start, stop):
    result = []
    for i, block in enumerate(blocks):
        if not re.match(start, " ".join(blocks[i:i+2]), re.I):
            continue
        part = []
        for paragraph in blocks[i+1:]:
            if re.match(stop, paragraph, re.I):
                break
            part.append(paragraph)
        lines = list(sentences(part))
        if len(lines) > len(result):
            result = lines
    return list(dict.fromkeys(result))


def recognition(root):
    notes = {"us-gaap:RevenueRecognitionPolicyTextBlock", "us-gaap:RevenueFromContractWithCustomerPolicyTextBlock",
             "us-gaap:RevenueFromContractWithCustomerTextBlock"}
    follow = {el.get("id"): el for el in root.iter("ix:continuation")}
    texts = []
    for node in root.iter("ix:nonnumeric"):
        if node.get("name") not in notes:
            continue
        seen = set()
        while node is not None and node not in seen:
            seen.add(node)
            texts.extend(paragraphs(node) or [" ".join(node.text_content().split())])
            node = follow.get(node.get("continuedat"))
    lines = [s for s in dict.fromkeys(sentences(texts)) if re.search(
        r"recogniz\w*|revenues? (?:from|consist|include|are|is)|subscriptions?|pay per|billed|pricing", s, re.I)]
    return sorted(lines, key=lambda s: not re.search(
        r"subscriptions?|licensed?|ratably|point in time|over time|delivery|shipped|usage|click|impression|commission|royalt", s, re.I))[:5]


BUSINESS = re.compile(
    r"^(?:(?:part\s+i\b[\s.:—-]*)?items?\s*1\b\.?(?:\s*(?:and|&|,)\s*2\b\.?)?[\s.:\-–—]*"
    r"(?:i\s+)?(?:description of (?:the )?)?(?:our )?business\b)", re.I)
SUMMARY = re.compile(
    r"^(?:business (?:summary|overview|description)|our (?:company|business)|company (?:profile|overview)|"
    r"description of (?:the )?business|nature of (?:the )?(?:business|operations)|overview|"
    r"about (?:us|[A-Z][\w'’.& -]{1,48}))\s*[:.]?$", re.I)
BIZ_WORDS = re.compile(
    r"\b(?:products?|services?|manufactur\w*|design\w*|develop\w*|providers?|customers?|commercializ\w*|"
    r"businesses|markets?|technolog\w*|network|solutions?|production|therap\w*|operations?|selling|"
    r"distribut\w*|industr\w*|exploration|investments?|retail\w*|bank\w*|platforms?|acquisition|"
    r"holding company|restaurants?|insurance|software|transport\w*|properties|research|supply|systems?|supplier\w*)\b", re.I)
ACTIVITY = re.compile(
    r"\b(?:is (?:now )?(?:an?|one|the|primarily|engaged|focused)|are (?:an?|one|the|primarily|engaged|focused)|"
    r"has operated|builds?|serves?|operates?|provides?|develops?|manufactures?|produces?|distributes?|offers?|designs?|delivers?|"
    r"specializes?|sells?|focus(?:es)? on|engages? in|franchises?|markets? and sells?)\b", re.I)
BOILERPLATE = re.compile(
    r"indicate by check|registrant is|united states securities|cautionary|"
    r"as (?:used|defined) (?:in|herein)|refer(?:s|red)? to (?:herein|as|the company)|"
    r"fiscal (?:calendar|year (?:ends?|ended))|no material changes|incorporated (?:in|under|on)|"
    r"non.gaap|non.cash expenses|legal entity separate|delaware (?:corporation|limited)|consolidated financial statements|filing status|"
    r"federal securities laws|statements? (?:are|is) based|(?:^|\s)non-gaap\b|"
    r"terms? (?:of|“|\"|')|stock exchange|trades? (?:on|under)|financial reporting|"
    r"significant accounting policies|interim financial statements|common stock|"
    r"^(?:However|In addition|Additionally|These|It |Such |This |They |As (?:a|discussed) |During |For the )", re.I)


def introductory(lines):
    """Prefer a description of operations over a date of incorporation or definitions."""
    choices = [line for line in lines[:35] if not BOILERPLATE.search(line)]
    def score(pair):
        index, line = pair
        return (3 * bool(re.search(r"^.{0,95}?\b(?:is (?:now )?(?:an?|one|the|engaged)|we are (?:an?|one|the)|we (?:build|provide|develop|operate|design))\b", line, re.I))
                + 4 * bool(ACTIVITY.search(line)) + 4 * bool(BIZ_WORDS.search(line))
                + min(2, len(BIZ_WORDS.findall(line)) / 2) - min(index * .35, 3.5)
                - 3 * bool(re.search(r"\b(?:could|may|might|uncertain|risk)\b", line, re.I)))
    if choices:
        best = max(enumerate(choices), key=score)
        if score(best) >= 2:
            return best[1]


def alternate_business(root, blocks):
    # Some issuers use their annual report as the 10-K and place the Item 1 cross-reference
    # in a separate index. Restrict this fallback to named sections and issuer notes.
    candidates = []
    for node in root.iter("ix:nonnumeric"):
        if not re.match(r"us-gaap:(?:NatureOfOperations|OrganizationConsolidation|BusinessDescription|"
                        r"DescriptionOfBusiness|NatureOfBusiness)", node.get("name", "")):
            continue
        part = list(sentences((paragraphs(node) or [" ".join(node.text_content().split())])[:35]))
        if introductory(part):
            candidates.append(part)
    for i, block in enumerate(blocks[:1800]):
        if not SUMMARY.match(block) and not re.match(r"^ABOUT [A-Z &]{2,45}\. ", block):
            continue
        if i+1 >= len(blocks) or blocks[i+1].isdigit():
            continue
        part = []
        for line in blocks[i:i+140]:
            if re.match(r"^(?:item\s*\d|risk factors|results of operations|consolidated (?:balance|statement)|"
                        r"management.s discussion|liquidity and capital|quantitative and qualitative)", line, re.I):
                break
            part.append(line)
        found = list(sentences(part))
        if introductory(found[:12]):
            candidates.append(found)
    if not candidates:
        # Some filing generators wrap each line inside another div. Leaf-only
        # extraction then loses the beginning of almost every sentence.
        bodies = list(dict.fromkeys(" ".join(node.text_content().split()) for node in root.iter("div", "p") if node is not root))
        # Some print layouts use one div per line. Use only complete, business-specific
        # sentences that start and end at paragraph boundaries, never an index.
        short = [s for s in bodies[:2200] if 0 < len(s) < 240]
        joined_lines = []
        for i, line in enumerate(short):
            if not re.search(r"\b(?:commercial banking|holding company|retail stores|retailer|the bank (?:is|offers)|"
                             r"(?:the corporation|the company) provides)\b", line, re.I):
                continue
            left = i
            while left > max(0, i-3) and not re.match(r"^[A-Z]", short[left]):
                left -= 1
            right = left
            while right+1 < min(len(short), left+6) and not short[right].endswith("."):
                right += 1
            joined_lines.extend(sentences([" ".join(short[left:right+1])]))
        if introductory(joined_lines):
            return list(dict.fromkeys(joined_lines))
        joined = [s for s in bodies if 80 < len(s) < 1800][:300]
        starts = list(sentences(joined))
        first = next((i for i, line in enumerate(starts) if not BOILERPLATE.search(line)
                      and ACTIVITY.search(line) and BIZ_WORDS.search(line)
                      and not re.search(r"cover page|prior year|per share|accounting|financial results|certif|stockholders", line, re.I)), None)
        if first is not None:
            return starts[first:first+90]
        return []
    return list(dict.fromkeys(max(candidates, key=lambda part: (bool(re.search(r"^We are (?:an?|one|the)\b", introductory(part) or "", re.I)), len(part))) + candidates[0][:5]))


def select_topics(out, lines, patterns, quarter=False):
    # Rank each sentence once and allocate distinct excerpts across the cards.
    preferred = {
        "customers": r"include|consist of|primarily|serve |sell to|range from|accounted for",
        "revenue_model": r"from|generate|subscriptions?|fees?|royalties|sale of",
        "products": r"manufacture|includes?|consist|offers?|develops?|designs?",
        "services": r"includes?|consist|offers?|provides?",
    }
    if quarter:
        lines = [s for s in lines if re.search(
            r"\b(increased?|decreased?|grew|declined?|higher|lower|million|billion|growth|compared)\b|[%$]", s, re.I)]
    else:
        lines = [s for s in lines if not SKIP.search(s) and not re.search(
            r"indicate by check|financial statements|financial reporting|securities laws|stock exchange", s, re.I)]
    used = set(out.get("intro", ()))
    candidates = {}
    for key, pattern in patterns.items():
        matches = [s for s in lines if re.search(pattern, s, re.I)]
        if key in preferred:
            matches.sort(key=lambda s: not re.search(preferred[key], s, re.I))
        candidates[key] = matches
    for i in range(3 if quarter else 6):
        for key in candidates:
            if i >= 4 and key not in ("products", "services"):
                continue
            line = next((s for s in candidates[key] if s not in used), None)
            if line:
                out.setdefault(key, []).append(line)
                used.add(line)


def risk_excerpts(raw, headings):
    """Attach complete sentences from the same Item 1A block, never the next risk."""
    from app.pipeline.filing_text import parse_sections
    from app.analysis.risk_factors import split_risks

    section_1a = next((s for s in parse_sections(raw.decode("utf-8", "replace"), "10-K")
                       if s.item == "1A"), None)
    if not section_1a:
        return {}
    paragraphs_1a = section_1a.paragraphs
    blocks = split_risks(paragraphs_1a)
    result = {}
    for heading in headings:
        block = next((b for b in blocks if b.heading == heading), None)
        if block is None:
            block = next((b for b in blocks if heading in b.text), None)
        if block:
            body = block.text.removeprefix(block.heading).strip()
        else:
            body = next((p["text"] for p in paragraphs_1a if heading in p["text"]), "")
        lines = list(dict.fromkeys(s for s in sentences(body.splitlines())
                                   if heading not in s and s not in heading and "…" not in s))
        if lines:
            # Keep context and prefer a concrete example or an exposure with figures.
            second = next((s for s in lines[1:6] if re.search(
                r"\d|for example|for instance|including|such as|in particular", s, re.I)), None)
            result[heading] = [lines[0], second] if second else lines[:2]
    return result


def research_context(lines, blocks):
    """Harvest evidence, not labels. Keep the opening business description
    and management's explanation of performance separate from risk scenarios."""
    passages = list(dict.fromkeys(lines[:12]))
    shares = [s for s in lines if "%" in s and re.search(r"net sales|revenues?|total sales", s, re.I)
              and re.search(r"represent|account|contribut|compris|comprised", s, re.I)][:8]
    # Sample several parts of Item 1. Selection never determines the visible
    # category, which is assigned only when a model cites the evidence.
    for pattern in (
        r"reportable segments|products? (?:include|consist)|(?:revenue|sales) (?:from|consist|include)|our (?:brands|portfolio)",
        r"our target market|our customers (?:are|include)|sell (?:directly )?to|customers include|customer base",
        r"distribution channels?|direct.to.consumer|via our|through (?:a |our )?(?:network|distributors|retailers)",
        r"(?:we (?:plan|intend|aim|seek|expect) to|we are investing|our (?:growth |marketing )?strategy|we (?:also )?introduce)",
        r"single.source|sole supplier|rely (?:heavily |primarily )?on|key supplier",
    ):
        candidates = [s for s in lines if s not in passages and re.search(pattern, s, re.I)]
        passages.extend(candidates[:3])
    discussion = section(blocks, r"item\s*7\b[\s.:–—-]*management", r"item\s*(?:7a|8)\b")
    explanations = [s for s in discussion if re.search(
        r"driven by|due (?:primarily )?to|reflect(?:ing|ed)|result(?:ed|ing) from|because of|offset by", s, re.I)]
    drivers = []
    for pattern in (r"cash (?:provided|used|from).*operating|operating cash", r"revenue|net sales",
                    r"gross margin|operating income|operating profit|selling expense|operating expenses",
                    r"volume|pricing|prices", r"investments? (?:to|in)|capital expenditures"):
        candidate = next((s for s in explanations if s not in drivers and re.search(pattern, s, re.I)), None)
        if candidate:
            drivers.append(candidate)
    return {"business": passages, "discussion": drivers, "shares": shares}


def extract(raw, form, *, cik=None, filed=None, groups=None, context=None):
    if form not in FORMS:
        return {}
    root = html.fromstring(raw, parser=html.HTMLParser(encoding="utf-8", no_network=True))
    blocks = paragraphs(root)
    if not blocks:
        blocks = re.split(r"\n\s*\n", root.text_content())
        blocks = [" ".join(s.split()) for s in blocks if s.strip()]
    out = {}
    if form == "10-K":
        if groups is not None:
            groups.extend(contributions(root, cik, filed))
        lines = section(blocks, BUSINESS.pattern, r"item\s*(?:1a|2)\b|^risk factors\s*$")
    else:
        lines = section(blocks, r"item\s*2\b[\s.:\-–—]*management", r"item\s*(?:3|4)\b|part\s+ii\b")
        select_topics(out, lines, QUARTER, quarter=True)
    risk_blocks = blocks
    if form == "10-Q":
        part = next((i for i, line in enumerate(blocks) if re.match(r"^part\s+ii\b", line, re.I)), len(blocks))
        risk_blocks = blocks[part:]
    risks = section(risk_blocks, r"item\s*1a\b[\s.:\-–—]*risk factors", r"item\s*(?:1b|1c|2)\b")
    if not risks and form == "10-K":
        risks = section(blocks, r"^risk factors\s+(?!\d)", r"item\s*(?:1b|1c|2)\b|^unresolved staff comments")
    selected = []
    for pattern in (r"competit|demand|customers?", r"suppl|manufactur|production", r"security|privacy|cyber",
                    r"regulat|legal|law", r"debt|credit|interest rate|liquidity", r"operations|business"):
        line = next((s for s in risks if s not in selected and len(s) < 340 and
                     re.search(pattern, s, re.I) and re.search(r"may |could |adversely|risk of|unable to", s, re.I)
                     and not re.match(r"^(?:This|These|Those|They|Such|It) ", s)), None)
        if line:
            selected.append(line)
    if selected:
        out["risks"] = selected
    policy = recognition(root)
    if policy:
        out["recognition"] = policy
    if form == "10-Q" or not introductory(lines):
        supplement = alternate_business(root, blocks)
        lines = list(dict.fromkeys(supplement + lines))
    intro = introductory(lines)
    if form == "10-Q" or not intro:
        # A new registrant may have only the segment note and interim MD&A.
        segments = next((s for s in sentences(blocks) if re.search(
            r"^(?:our|the (?:company|corporation)(?:'s|’s)?) (?:\w+ )?reportable segments (?:are|include|consist of)\b",
            s, re.I)), None)
        if segments and (not intro or not re.search(r"^.{0,65}\b(?:is an?|we (?:are|operate|build|provide))\b", intro, re.I)):
            intro = segments
    if intro:
        out["intro"] = [intro]
    if form == "10-K" and context is not None:
        context.update(research_context(lines, blocks))
    if form == "10-K" or intro:
        select_topics(out, lines, TOPICS)
    return out


def latest(report, form):
    return next((f for f in report["filings"] if f["form"] == form), None)


def current(report, saved):
    return {form: item for form, item in saved.items() if form in FORMS
            and (latest(report, form) or {}).get("accession_number") == item["accession"]}


def generate(catalog: Path, directory, featured, limit, *, cached=None):
    path = catalog / "narratives.json"
    saved = json.loads(path.read_bytes()) if path.exists() else {}
    details_path = catalog / "details.json"
    details = json.loads(details_path.read_bytes()) if details_path.exists() else {}
    pending, urgent, upgrades, seen, output = [], [], [], set(), {}
    for ticker, _, cik, mode in directory["entries"]:
        if not mode or cik in seen:
            continue
        seen.add(cik)
        report = json.loads(gzip.decompress((catalog / "reports" / f"{cik}.bin").read_bytes()))
        prior = saved.get(cik, {})
        kept = current(report, prior)
        if kept:
            output[cik] = kept
        for form in sorted(FORMS):
            doc = latest(report, form)
            if not doc or not doc.get("document") or (form in kept and (form != "10-K" or ("riskDetails" in kept[form] and "shares" in kept[form].get("context", {})))):
                continue
            acc = doc["accession_number"]
            url = doc["document"]
            name = url.split("/")[-1]
            if not (re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc) and re.fullmatch(r"[a-zA-Z0-9_-]+(?:\.[a-zA-Z0-9_-]+)*\.(?:html?|txt)", name, re.I)
                    and url == filing_url(cik, acc, name)):
                continue
            if cached and not (cached / (acc + ".htm")).exists():
                continue
            # A missing first profile takes priority over extra quarterly commentary.
            # Replacements are also urgent so the older accession is never displayed.
            primary = form == "10-K" or not latest(report, "10-K")
            queue = urgent if primary or form in prior or ticker in featured else pending
            if form in kept:
                queue = upgrades
            queue.append((cik, form, acc, url, doc["filing_date"]))
    offset = (date.today().toordinal() * 173) % max(1, len(pending))
    # Rotate both queues so one batch of inaccessible URLs cannot starve later issuers.
    first = (date.today().toordinal() * 97) % max(1, len(urgent))
    jobs = urgent[first:] + urgent[:first] + pending[offset:] + pending[:offset]
    # Backfill previously published annual reports without starving new filings.
    start = (date.today().toordinal() * 31) % max(1, len(upgrades))
    upgrades = upgrades[start:] + upgrades[:start]
    reserve = min(len(upgrades), max(1, limit // 3))
    jobs = jobs[:limit-reserve] + upgrades + jobs[limit-reserve:]
    for cik, form, acc, url, filed in jobs[:limit]:
        try:
            raw = ((cached / (acc + ".htm")).read_bytes() if cached else
                   get_sec_client().get_bytes(url, cache_key=f"filings/{acc}.htm", max_age_seconds=None))
            groups = []
            context = {}
            topics = extract(raw, form, cik=cik, filed=filed, groups=groups, context=context)
            item = dict(accession=acc, topics=topics, groups=groups)
            if form == "10-K":
                item["context"] = context
                extra = details.get(cik, {})
                headings = (extra.get("risks") if extra.get("accession") == acc else None) or topics.get("risks", [])
                try:
                    item["riskDetails"] = risk_excerpts(raw, headings) if headings else {}
                except Exception as exc:
                    print("Risk details unavailable", cik, type(exc).__name__)
            output.setdefault(cik, {})[form] = item
        except Exception as exc:
            print("Profile unavailable", cik, form, type(exc).__name__)
    path.write_text(json.dumps(output, ensure_ascii=False, separators=(",", ":")), encoding="utf8")
    print("Company profiles", sum(any(f["topics"] for f in pair.values()) for pair in output.values()))
