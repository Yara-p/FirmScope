"""Publish short, attributable excerpts from the issuer's own periodic reports."""
import gzip
import json
import re
from datetime import date
from pathlib import Path

from lxml import html

from app.data_sources.sec import filing_url, get_sec_client
from scripts.pages_catalog import FORMS

# Choose evidence by topic. The text is always taken verbatim from the section.
TOPICS = {
    "products": r"\b(products?|manufactur\w+|devices?|hardware|designs?|platforms?)\b",
    "services": r"\b(services?|solutions?|software|provides?)\b",
    "revenue_model": r"\b(revenues?|generate[sd]? income|subscriptions?|fees?|royalties|net sales)\b",
    "customers": r"\b(customers?|clients?|consumers?|subscribers?|members?|patients?)\b",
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


def sentences(raw, form):
    if form not in FORMS:
        return []
    root = html.fromstring(raw, parser=html.HTMLParser(encoding="utf-8", no_network=True))
    blocks = []
    tags = {"p", "div", "li", "h1", "h2", "h3", "h4", "td"}
    for el in root.iter(*tags):
        if any(child.tag in tags for child in el.iterdescendants()):
            continue
        text = " ".join(el.text_content().split())
        if text:
            blocks.append(text)
    annual = form == "10-K"
    start = r"item\s*1\b[\s.:\-–—]*business\b" if annual else r"item\s*2\b[\s.:\-–—]*management"
    stop = r"item\s*(?:1a|2)\b" if annual else r"item\s*(?:3|4)\b|part\s+ii\b"
    result = []
    for i, block in enumerate(blocks):
        if not re.match(start, block + " " + (blocks[i+1] if i+1 < len(blocks) else ""), re.I):
            continue
        section = []
        for paragraph in blocks[i+1:]:
            if re.match(stop, paragraph, re.I):
                break
            if len(paragraph) < 50:
                continue
            for text in re.split(r"(?<!\b[A-Z]\.[A-Z]\.)(?<!Inc\.)(?<!Corp\.)(?<=\.)\s+(?=[A-Z])", paragraph):
                if (50 <= len(text) <= 540 and text.endswith(".") and re.match(r'^[A-Z“"]', text)
                        and len(text.split()) >= 8 and not SKIP.search(text)):
                    section.append(text)
        if len(section) > len(result):
            result = section
    return list(dict.fromkeys(result))


def extract(raw, form):
    lines = sentences(raw, form)
    if not lines:
        return {}
    out = {}
    if form == "10-K":
        intro = next((s for s in lines[:12] if re.search(
            r"\b(is (?:now )?(?:an?|one|the)|are (?:an?|one|the)|serve[s]?|operates?|provides?|develops?|offers?|designs?|manufactures?|sells?|delivers?|specializes?)\b", s, re.I)), None)
        if not intro:
            intro = lines[0]
        if intro:
            out["intro"] = [intro]
            lines.remove(intro)
    groups = TOPICS if form == "10-K" else QUARTER
    for _ in range(2):
        for key, pattern in groups.items():
            line = next((s for s in lines if re.search(pattern, s, re.I) and
                         (form == "10-K" or re.search(r"\b(increased?|decreased?|grew|declined?|higher|lower|million|billion|growth|compared)\b|[%$]", s, re.I))), None)
            if line:
                out.setdefault(key, []).append(line)
                lines.remove(line)
    return out


def latest(report, form):
    return next((f for f in report["filings"] if f["form"] == form), None)


def current(report, saved):
    return {form: item for form, item in saved.items() if form in FORMS
            and (latest(report, form) or {}).get("accession_number") == item["accession"]}


def generate(catalog: Path, directory, featured, limit, *, cached=None):
    path = catalog / "narratives.json"
    saved = json.loads(path.read_bytes()) if path.exists() else {}
    pending, urgent, seen, output = [], [], set(), {}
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
            if not doc or not doc.get("document") or form in kept:
                continue
            acc = doc["accession_number"]
            url = doc["document"]
            name = url.split("/")[-1]
            if not (re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc) and re.fullmatch(r"[\w-]+\.html?", name, re.I)
                    and url == filing_url(cik, acc, name)):
                continue
            if cached and not (cached / (acc + ".htm")).exists():
                continue
            (urgent if (prior and form in prior) or ticker in featured else pending).append((cik, form, acc, url))
    offset = (date.today().toordinal() * 173) % max(1, len(pending))
    jobs = urgent + pending[offset:] + pending[:offset]
    for cik, form, acc, url in jobs[:limit]:
        try:
            raw = ((cached / (acc + ".htm")).read_bytes() if cached else
                   get_sec_client().get_bytes(url, cache_key=f"filings/{acc}.htm", max_age_seconds=None))
            topics = extract(raw, form)
            output.setdefault(cik, {})[form] = dict(accession=acc, topics=topics)
        except Exception as exc:
            print("Profile unavailable", cik, form, type(exc).__name__)
    path.write_text(json.dumps(output, ensure_ascii=False, separators=(",", ":")), encoding="utf8")
    print("Company profiles", sum(any(f["topics"] for f in pair.values()) for pair in output.values()))
