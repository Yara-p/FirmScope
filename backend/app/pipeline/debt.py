"""债券清单（SPEC 5.3 第 7 点、8.6 第 1 点；用户 2026-12-06 批准的三层口径）。

1. XBRL：申报实例里 us-gaap:DebtInstrumentAxis 的维度事实（面值 / 票息 / 到期）。
2. table：规则解析债务附注表格（原始 HTML），行标签里的 “x.xxx% … due 20xx”、到期日、本金列。
3. llm：前两层都没有逐只清单时，由 LLM 从附注文字抽取（见 extraction/credit_tasks.py），标“待核对”。

前两层都是确定性代码：选“完整行”（票息 + 到期 + 本金都有）更多的一层，平手用 XBRL。
清单本金合计与 XBRL Total Debt、表格自己的合计行核对，结果写进 details.reconciliation。
每份申报只解析一次（bonds 表按 filing_id 存）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from lxml import etree
from lxml import html as lxml_html
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Bond, Company, Filing
from app.pipeline.filing_text import fetch_html
from app.pipeline.xbrl_segments import NS, fetch_xbrl_files, member_label, parse_labels

PARSER_VERSION = "debt-1"

# ---------------------------------------------------------------- 公共

_PCT = re.compile(r"(\d{1,2}(?:\.\d{1,4})?)\s*%")
_DUE = re.compile(r"\bdue\s+(?:in\s+)?(?:\w+\s+\d{1,2},\s*)?((?:19|20)\d{2})\b", re.I)
_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/((?:19|20)\d{2})\b")
_YEAR = re.compile(r"^(?:19|20)\d{2}$")
_YEAR_RANGE = re.compile(r"^((?:19|20)\d{2})\s*[-–—]\s*((?:19|20)\d{2})$")
_AMOUNT = re.compile(r"^\(?\$?\s*(\d{1,3}(?:,\d{3})+|\d+)\)?$")
_SKIP = re.compile(r"^(total|less|unamortized|net\b|hedge|fair value|current portion|non-?current|long-term portion|"
                   r"short-term portion|debt issuance|issuance costs|premium|discount|carrying|accrued|"
                   r"total long-term|other\b)", re.I)
_LOAN = re.compile(r"credit facilit|term loan|revolv|commercial paper|finance lease|capital lease|bank loan|"
                   r"notes payable|borrowings", re.I)
_BOND_WORDS = re.compile(r"\b(notes?|debentures?|bonds?|issuance|senior|subordinated)\b", re.I)
_CCY = [(re.compile(r"sterling|£|gbp", re.I), "GBP"), (re.compile(r"euro|€|eur\b", re.I), "EUR"),
        (re.compile(r"yen|¥|jpy", re.I), "JPY"), (re.compile(r"swiss|chf", re.I), "CHF"),
        (re.compile(r"canadian|cad\b", re.I), "CAD"), (re.compile(r"australian|aud\b", re.I), "AUD")]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip()


def _currency(label: str) -> str | None:
    for pat, ccy in _CCY:
        if pat.search(label):
            return ccy
    return None


@dataclass
class DebtRow:
    key: str
    name: str
    coupon: float | None = None
    coupon_max: float | None = None
    maturity_year: int | None = None
    maturity_year_max: int | None = None
    maturity_date: date | None = None
    principal: float | None = None
    principal_prior: float | None = None
    currency: str | None = None
    issuer: str | None = None
    rate_type: str | None = None
    is_loan: bool = False
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def complete(self) -> bool:
        return (self.coupon is not None and self.coupon_max is None and self.maturity_year is not None
                and self.maturity_year_max is None and self.principal is not None)


@dataclass
class DebtList:
    source: str                      # xbrl | table
    rows: list[DebtRow]
    as_of: date | None
    table_total: float | None = None
    note: str = ""

    @property
    def complete_count(self) -> int:
        return sum(r.complete for r in self.rows)

    @property
    def total(self) -> float:
        return sum(r.principal or 0 for r in self.rows)


# ---------------------------------------------------------------- 第 2 层：债务附注表格


def _cells(tr: Any) -> list[str]:
    """一行的单元格文本：去掉空格子，把单独的 “$” 并入后一格、单独的 “%” / “)” 并入前一格。"""
    raw = [_norm(td.text_content()) for td in tr.iter("td", "th")]
    out: list[str] = []
    pending = ""
    for c in raw:
        if not c:
            continue
        if c in {"$", "€", "£"}:
            pending = c
            continue
        if c in {"%", ")", ")%"} and out:
            out[-1] += c
            continue
        out.append((pending + c) if pending and not c.startswith(pending) else c)
        pending = ""
    return out


def _amount(cell: str) -> float | None:
    c = cell.replace("$", "").replace("€", "").replace("£", "").strip()
    if _YEAR.match(c):                    # 1990–2099 之间、没有千分位的 4 位数视为年份
        return None
    m = _AMOUNT.match(c)
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    return -v if c.startswith("(") else v


def _scale(text: str) -> float | None:
    t = text.lower()
    if re.search(r"in millions|\(millions\)|millions of", t):
        return 1e6
    if re.search(r"in thousands|\(thousands\)|thousands of", t):
        return 1e3
    if re.search(r"in billions", t):
        return 1e9
    return None


def _is_candidate(rows: list[list[str]]) -> bool:
    n = 0
    for cells in rows:
        if len(cells) < 2:
            continue
        label = cells[0]
        if (_PCT.search(label) or _BOND_WORDS.search(label)) and any(_amount(c) is not None for c in cells[1:]):
            if _PCT.search(" ".join(cells)) or _DUE.search(label):
                n += 1 if not (_PCT.search(label) and re.search(r"notes|debentures|bonds", label, re.I)) else 2
    return n >= 2           # 至少两行债券；行标签本身写明 “x% notes” 的一行即可（AAPL 只有一行汇总）


def _parse_row(cells: list[str], header: str, issuer: str | None, idx: int) -> DebtRow | None:
    label = cells[0]
    rest = cells[1:]
    if _SKIP.match(label) or not rest:
        return None
    amounts = [a for a in (_amount(c) for c in rest) if a is not None]
    if not amounts:
        return None
    is_loan = bool(_LOAN.search(label)) and not _PCT.search(label)
    label_pcts = [float(x) / 100 for x in _PCT.findall(label)]
    if not label_pcts and not is_loan and not _BOND_WORDS.search(label):
        return None
    row = DebtRow(key=f"t{idx}:{label[:100]}", name=label, issuer=issuer, is_loan=is_loan,
                  currency=_currency(label), details={"row_text": " | ".join(cells)[:300]})
    # 票息：行标签优先；否则表头写明 Stated / Coupon 时取单元格里的利率（有 Effective 列时取前一半）
    pcts = [round(x, 6) for x in label_pcts]
    if not pcts and re.search(r"stated|coupon", header, re.I):
        cell_pcts = [round(float(x) / 100, 6) for c in rest for x in _PCT.findall(c)]
        if re.search(r"effective", header, re.I):
            cell_pcts = cell_pcts[: max(1, len(cell_pcts) // 2)]
        pcts = cell_pcts
    if pcts:
        row.coupon, mx = min(pcts), max(pcts)
        row.coupon_max = mx if mx != row.coupon else None
    if re.search(r"floating|variable|sofr|libor", label, re.I):
        row.rate_type = "floating"
    elif row.coupon is not None:
        row.rate_type = "fixed"
    # 到期：到期日单元格 > 单元格里的年份 / 年份区间 > 行标签 “due 20xx”
    years: list[int] = []
    for c in rest:
        d = _DATE.search(c)
        if d and "&" not in c:
            row.maturity_date = date(int(d.group(3)), int(d.group(1)), int(d.group(2)))
            years = [row.maturity_date.year]
            break
        if _YEAR.match(c):
            years.append(int(c))
        elif (m := _YEAR_RANGE.match(c)) is not None:
            years += [int(m.group(1)), int(m.group(2))]
    if not years:
        years = [int(y) for y in _DUE.findall(label)]
    if years:
        row.maturity_year = min(years)
        row.maturity_year_max = max(years) if max(years) != min(years) else None
    row.principal = amounts[0]
    if len(amounts) > 1 and not re.search(r"accreted|carrying|fair", header, re.I):
        row.principal_prior = amounts[1]
    return row


def parse_debt_tables(html: str) -> DebtList | None:
    """找出债务附注里的逐只债券表（跨页拆开的相邻表合并），返回行数最多的一组。数值单位尚未换算。"""
    # 显式按 UTF-8 解析：没有 <meta charset> 时 lxml 会按 latin-1 读字节，&nbsp; 变乱码，金额解析失败
    doc = lxml_html.fromstring(html.encode("utf-8", "replace"), parser=lxml_html.HTMLParser(encoding="utf-8"))
    tables = list(doc.iter("table"))
    groups: list[list[int]] = []
    for i, tb in enumerate(tables):
        rows = [_cells(tr) for tr in tb.iter("tr")]
        if not _is_candidate(rows):
            continue
        if groups and groups[-1][-1] == i - 1:
            groups[-1].append(i)
        else:
            groups.append([i])
    best: DebtList | None = None
    for g in groups:
        out: list[DebtRow] = []
        issuer: str | None = None
        header = ""
        total: float | None = None
        scale_text = ""
        for ti in g:
            tb = tables[ti]
            scale_text += " " + _norm(tb.text_content())[:400]
            prev = tb.getprevious()
            hops = 0
            while prev is not None and hops < 3:
                scale_text += " " + _norm(prev.text_content())[-400:]
                prev = prev.getprevious()
                hops += 1
            for tr in tb.iter("tr"):
                cells = _cells(tr)
                if not cells:
                    continue
                joined = " ".join(cells)
                if not any(_amount(c) is not None for c in cells[1:]) and not _PCT.search(cells[0]):
                    if len(cells) == 1 and cells[0].endswith(":") and not re.search(r"issuances?:", cells[0], re.I):
                        issuer = cells[0].rstrip(":").strip()
                    elif len(cells) > 1 or not cells[0].endswith(":"):
                        header += " " + joined
                    continue
                first_is_amount = _amount(cells[0]) is not None
                if first_is_amount or re.match(r"^total\b.*(principal|debt)", cells[0], re.I):
                    vals = [a for a in (_amount(c) for c in cells) if a is not None]
                    if vals and (first_is_amount or total is None):
                        total = vals[0]
                    continue
                r = _parse_row(cells, header, issuer, len(out))
                if r is not None:
                    out.append(r)
        if not out:
            continue
        cand = DebtList("table", out, None, total)
        cand.details_scale = _scale(scale_text)          # type: ignore[attr-defined]
        if best is None or (cand.complete_count, len(cand.rows)) > (best.complete_count, len(best.rows)):
            best = cand
    return best


def apply_scale(dl: DebtList, reference_total: float | None) -> None:
    """表格数值换算成 USD：表头写了单位就用；没写时选让合计最接近 XBRL Total Debt 的单位。"""
    scale = getattr(dl, "details_scale", None)
    how = "表头单位"
    if scale is None:
        if reference_total:
            scale = min((1e6, 1e3, 1.0), key=lambda s: abs(dl.total * s - reference_total))
            how = "按 XBRL Total Debt 推断单位"
        else:
            scale = 1e6
            how = "未写单位，按 millions"
    for r in dl.rows:
        r.principal = r.principal * scale if r.principal is not None else None
        r.principal_prior = r.principal_prior * scale if r.principal_prior is not None else None
    if dl.table_total is not None:
        dl.table_total *= scale
    dl.note = how


# ---------------------------------------------------------------- 第 1 层：XBRL 维度事实

DEBT_AXIS = "us-gaap:DebtInstrumentAxis"
RANGE_AXIS = "srt:RangeAxis"
# 期末未偿金额优先；FaceAmount 常是发行时的规模（MSFT 的 “2009 issuance of $3.8 billion”），放最后
_FACE = ["DebtInstrumentPrincipalOutstanding", "DebtInstrumentCarryingAmount", "LongTermDebt", "DebtInstrumentFaceAmount"]
_RATE = "DebtInstrumentInterestRateStatedPercentage"
_MAT_DATE = "DebtInstrumentMaturityDate"
_MAT_YEARS = ["DebtInstrumentMaturityYear", "DebtInstrumentMaturityYearRangeStart", "DebtInstrumentMaturityYearRangeEnd"]
_WANTED = set(_FACE) | {_RATE, _MAT_DATE, *_MAT_YEARS}


def parse_debt_instance(data: bytes, labels: dict[str, str], period_end: date) -> DebtList | None:
    root = etree.fromstring(data)
    ctx: dict[str, tuple[date | None, tuple[tuple[str, str], ...]]] = {}
    for c in root.findall("x:context", NS):
        dims = tuple((m.get("dimension"), (m.text or "").strip()) for m in c.iterfind(".//xbrldi:explicitMember", NS))
        p = c.find("x:period", NS)
        e, i = p.find("x:endDate", NS), p.find("x:instant", NS)
        end = (i if i is not None else e)
        ctx[c.get("id")] = (date.fromisoformat(end.text.strip()[:10]) if end is not None else None, dims)
    members: dict[str, dict[str, Any]] = {}
    for el in root:
        if not isinstance(el.tag, str) or el.text is None:
            continue
        q = etree.QName(el)
        if q.localname not in _WANTED or el.get("contextRef") not in ctx:
            continue
        end, dims = ctx[el.get("contextRef")]
        dmap = dict(dims)
        if DEBT_AXIS not in dmap or set(dmap) - {DEBT_AXIS, RANGE_AXIS}:
            continue
        member = dmap[DEBT_AXIS]
        rng = dmap.get(RANGE_AXIS)
        m = members.setdefault(member, {"rates": [], "years": [], "face": {}, "dates": []})
        txt = el.text.strip()
        if q.localname == _RATE:
            try:                          # 票息不随期间变：取所有期间出现的值
                m["rates"].append((round(float(txt), 6), rng))
            except ValueError:
                pass
        elif q.localname == _MAT_DATE:
            try:
                m["dates"].append(date.fromisoformat(txt[:10]))
            except ValueError:
                pass
        elif q.localname in _MAT_YEARS:
            if re.fullmatch(r"\d{4}", txt):
                m["years"].append(int(txt))
        elif end is not None:
            try:
                m["face"].setdefault(q.localname, {})[end] = float(txt)
            except ValueError:
                pass
    rows: list[DebtRow] = []
    for member, m in members.items():
        principal = prior = None
        for concept in _FACE:
            series = m["face"].get(concept)
            if series and period_end in series:
                principal = series[period_end]
                earlier = sorted(d for d in series if d < period_end)
                prior = series[earlier[-1]] if earlier else None
                break
        if principal is None:
            continue
        name = member_label(member, labels)
        r = DebtRow(key=f"x:{member}"[:128], name=name, principal=principal, principal_prior=prior,
                    currency=_currency(name), details={"xbrl_member": member})
        rates = sorted({v for v, _ in m["rates"]})
        if rates:
            r.coupon = rates[0]
            r.coupon_max = rates[-1] if len(rates) > 1 else None
            r.rate_type = "fixed"
        years = sorted(set(m["years"]) | {d.year for d in m["dates"]})
        if m["dates"] and len(set(m["dates"])) == 1:
            r.maturity_date = m["dates"][0]
        if years:
            r.maturity_year = years[0]
            r.maturity_year_max = years[-1] if len(years) > 1 else None
        rows.append(r)
    if not rows:
        return None
    return DebtList("xbrl", rows, period_end)


# ---------------------------------------------------------------- 入库


def latest_10k(session: Session, company: Company) -> Filing | None:
    return session.scalars(select(Filing).where(Filing.company_id == company.id, Filing.form == "10-K")
                           .order_by(Filing.filing_date.desc())).first()


def build_list(company: Company, filing: Filing, reference_total: float | None) -> DebtList | None:
    """两层确定性解析，选完整行更多的一层。网络 / 解析失败时该层视为没有。"""
    xbrl = table = None
    period_end = filing.report_date
    if period_end is not None:
        try:
            inst, label_sources = fetch_xbrl_files(company.cik, filing.accession_number)
            if inst is not None:
                labels: dict[str, str] = {}
                for src in label_sources:
                    try:
                        labels.update(parse_labels(src))
                    except etree.XMLSyntaxError:
                        continue
                xbrl = parse_debt_instance(inst, labels, period_end)
        except Exception:  # noqa: BLE001 — 某一层失败不影响另一层
            xbrl = None
    try:
        table = parse_debt_tables(fetch_html(filing))
        if table is not None:
            table.as_of = period_end
            apply_scale(table, reference_total)
    except Exception:  # noqa: BLE001
        table = None
    cands = [c for c in (xbrl, table) if c is not None]
    if not cands:
        return None

    def reconciles(c: DebtList) -> bool:
        ref = c.table_total or reference_total
        return bool(ref) and abs(c.total - ref) <= 0.1 * abs(ref)

    # 先看本金合计能否和总额对上（±10%），再看完整行数，平手用 XBRL
    return max(cands, key=lambda c: (reconciles(c), c.complete_count, c.source == "xbrl"))


def reconcile(dl: DebtList, reference_total: float | None) -> dict[str, Any]:
    total = dl.total
    out: dict[str, Any] = {"list_total": total, "xbrl_total_debt": reference_total, "table_total": dl.table_total}
    if reference_total:
        out["diff_vs_xbrl"] = (total - reference_total) / reference_total
    if dl.table_total:
        out["diff_vs_table_total"] = (total - dl.table_total) / dl.table_total
    return out


def ensure_bonds(session: Session, company: Company, reference_total: float | None, *, force: bool = False) -> list[Bond]:
    """最新 10-K 的债券清单（确定性两层）。已入库则直接返回；LLM 补的行（source = llm）不在这里生成。"""
    filing = latest_10k(session, company)
    if filing is None:
        return []
    rows = session.scalars(select(Bond).where(Bond.company_id == company.id, Bond.filing_id == filing.id)
                           .order_by(Bond.seq)).all()
    if rows and not force and all(r.details.get("parser") == PARSER_VERSION for r in rows if r.source != "llm"):
        return [r for r in rows if r.source != "none"]
    session.execute(delete(Bond).where(Bond.company_id == company.id, Bond.source != "llm"))
    session.execute(delete(Bond).where(Bond.company_id == company.id, Bond.filing_id != filing.id))
    dl = build_list(company, filing, reference_total)
    if dl is None:
        # 空结果也记一行“标记”，避免每次打开页面都重新下载解析
        session.add(Bond(company_id=company.id, filing_id=filing.id, seq=-1, key="__none__", name="",
                         source="none", details={"parser": PARSER_VERSION}))
        session.commit()
        return []
    rec = reconcile(dl, reference_total)
    for i, r in enumerate(dl.rows):
        session.add(Bond(company_id=company.id, filing_id=filing.id, seq=i, key=r.key, name=r.name, coupon=r.coupon,
                         coupon_max=r.coupon_max, maturity_year=r.maturity_year,
                         maturity_year_max=r.maturity_year_max, maturity_date=r.maturity_date,
                         principal=r.principal, principal_prior=r.principal_prior, currency=r.currency,
                         seniority=None, rate_type=r.rate_type or ("unknown" if not r.is_loan else None),
                         issuer=r.issuer, source=dl.source, needs_review=False,
                         details={**r.details, "parser": PARSER_VERSION, "is_loan": r.is_loan,
                                  "as_of": dl.as_of.isoformat() if dl.as_of else None, "reconciliation": rec,
                                  "scale_note": dl.note}))
    session.commit()
    return list(session.scalars(select(Bond).where(Bond.company_id == company.id, Bond.filing_id == filing.id)
                                .order_by(Bond.seq)).all())


# ---------------------------------------------------------------- XBRL 里公司自己标注的评级


def parse_instance_ratings(data: bytes, labels: dict[str, str]) -> list[dict[str, Any]]:
    """DebtInstrumentCreditRating（如 MSFT 的 AAA / UnsecuredDebtMember）。返回 [{rating, scope, as_of}]。"""
    root = etree.fromstring(data)
    ctx: dict[str, tuple[date | None, list[tuple[str, str]]]] = {}
    for c in root.findall("x:context", NS):
        dims = [(m.get("dimension"), (m.text or "").strip()) for m in c.iterfind(".//xbrldi:explicitMember", NS)]
        p = c.find("x:period", NS)
        e = p.find("x:instant", NS)
        if e is None:
            e = p.find("x:endDate", NS)
        ctx[c.get("id")] = (date.fromisoformat(e.text.strip()[:10]) if e is not None else None, dims)
    out = []
    seen = set()
    for el in root:
        if not isinstance(el.tag, str) or el.text is None:
            continue
        if etree.QName(el).localname != "DebtInstrumentCreditRating":
            continue
        end, dims = ctx.get(el.get("contextRef"), (None, []))
        scope = "、".join(member_label(m, labels) for _, m in dims) or "Issuer"
        key = (el.text.strip(), scope)
        if key in seen:
            continue
        seen.add(key)
        out.append({"rating": el.text.strip()[:16], "scope": scope, "as_of": end})
    return out


def ensure_xbrl_ratings(session: Session, company: Company, filing: Filing) -> None:
    from app.models import Rating

    if session.scalars(select(Rating).where(Rating.company_id == company.id, Rating.filing_id == filing.id,
                                            Rating.source.in_(("xbrl", "none")))).first() is not None:
        return
    session.execute(delete(Rating).where(Rating.company_id == company.id, Rating.source.in_(("xbrl", "none"))))
    found: list[dict[str, Any]] = []
    try:
        inst, label_sources = fetch_xbrl_files(company.cik, filing.accession_number)
        if inst is not None:
            labels: dict[str, str] = {}
            for src in label_sources:
                try:
                    labels.update(parse_labels(src))
                except etree.XMLSyntaxError:
                    continue
            found = parse_instance_ratings(inst, labels)
    except Exception:  # noqa: BLE001
        found = []
    if not found:
        session.add(Rating(company_id=company.id, filing_id=filing.id, agency="", rating="", scope="",
                           source="none", citations=[]))
    for r in found:
        session.add(Rating(company_id=company.id, filing_id=filing.id, agency="未说明", rating=r["rating"],
                           scope=r["scope"], as_of=r["as_of"], source="xbrl", citations=[]))
    session.commit()
