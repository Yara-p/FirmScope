"""XBRL 标准化（SPEC 5.3）。

输入：一家公司的全部原始事实（含每个申报版本）。
输出：按标准科目、按财年 / 季度 / TTM 整理好的数值，每个数值都带出处和推算方法。

1. 标签映射：knowledge/xbrl_concepts.yaml，按期间逐个选择候选标签，记录用到的标签。
2. 10-Q 累计值：单季 = 本期 YTD − 上期 YTD（method=ytd_diff）。
3. 第四季度：全年 − 前三季度累计（fy_minus_9m），或全年 − Q1−Q2−Q3（fy_minus_q123）。
4. 重述：同一标签同一期间有多个值时取最新申报的值，restated 标记 + 保留旧值。
5. 财年对齐：每个期间附日历季度标签（CY2024Q2），TTM = 最近 4 个单季之和。
（第 6 点分部、第 7 点债务明细不在 companyfacts 中，分别在阶段 3、阶段 7 处理。）
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.data_sources.base import Fact

CONCEPTS_PATH = Path(__file__).resolve().parent.parent / "knowledge" / "xbrl_concepts.yaml"

ANNUAL_DAYS = (350, 380)
QUARTER_DAYS = (80, 100)
YTD_TARGETS = {1: 91, 2: 182, 3: 273}
YTD_TOLERANCE = 20
ANNUAL_FORMS = {"10-K", "10-K/A"}
# 只用定期报告里的财务报表数据；8-K、委托书（DEF 14A）、债券募集说明书（424B）等里的 XBRL 不参与
STATEMENT_FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A"}


# ---------------------------------------------------------------- 定义

@dataclass(frozen=True)
class ConceptDef:
    id: str
    name: str
    name_en: str
    kind: str                         # duration | instant
    unit: str
    additive: bool
    candidates: tuple[tuple[str, ...], ...]   # 每个候选是一个或多个 "taxonomy:Tag"（多个表示求和）；"-" 前缀 = 取相反数
    fallback_from: int | None = None          # candidates[fallback_from:] 是 fallback 候选
    absent_guard: tuple[str, ...] = ()        # 公司报过其中任一标签时，不用 fallback 候选


@lru_cache
def load_concepts(path: Path = CONCEPTS_PATH) -> dict[str, ConceptDef]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    out = {}
    for cid, c in raw.items():
        def q(t: str) -> str:
            return t if ":" in t else f"us-gaap:{t}"
        cands = [(q(t),) for t in c.get("tags", [])]
        cands += [tuple(q(t) for t in group) for group in c.get("sum_of", [])]
        fb = c.get("fallback") or {}
        fallback_from = len(cands) if fb else None
        sign = "-" if fb.get("negate") else ""
        cands += [(sign + q(t),) for t in fb.get("tags", [])]
        out[cid] = ConceptDef(id=cid, name=c["name"], name_en=c["name_en"], kind=c["kind"], unit=c["unit"],
                              additive=bool(c.get("additive", True)), candidates=tuple(cands),
                              fallback_from=fallback_from,
                              absent_guard=tuple(q(t) for t in fb.get("only_if_absent", [])))
    return out


@dataclass(frozen=True)
class Period:
    period_type: str                  # FY | Q | TTM | I（时点）
    fiscal_year: int
    fiscal_period: str                # FY | Q1..Q4
    start: date | None
    end: date

    @property
    def calendar_period(self) -> str:
        return calendar_quarter(self.end)


@dataclass(frozen=True)
class StdValue:
    value: float
    period: Period
    tags: tuple[str, ...]
    accessions: tuple[str, ...]
    method: str                       # reported | reported_3m | ytd_diff | ytd_minus_quarters | fy_minus_9m |
                                      # fy_minus_q123 | sum_4q | sum_of_tags
    restated: bool = False
    prior_values: tuple[float, ...] = ()
    note: str | None = None

    def inputs(self) -> dict[str, Any]:
        d: dict[str, Any] = {"tags": list(self.tags), "accessions": list(self.accessions), "method": self.method}
        if self.restated:
            d["restated"] = True
            d["prior_values"] = list(self.prior_values)
        if self.note:
            d["note"] = self.note
        return d


@dataclass(frozen=True)
class FiscalYear:
    label: int
    start: date
    end: date
    quarter_ends: tuple[date | None, date | None, date | None]   # Q1..Q3 期末；Q4 期末 = end
    in_progress: bool = False         # 还没有 10-K；end 是按上一财年长度推算的，不能用作 Q4 / FY

    def q_end(self, k: int) -> date | None:
        if k == 4:
            return None if self.in_progress else self.end
        return self.quarter_ends[k - 1]


def calendar_quarter(d: date) -> str:
    """把期末日期归到最近的日历季末，例如 2024-09-28 → CY2024Q3，2025-02-01 → CY2024Q4。"""
    candidates = []
    for y in (d.year - 1, d.year, d.year + 1):
        for q, (m, day) in enumerate(((3, 31), (6, 30), (9, 30), (12, 31)), start=1):
            candidates.append((abs((date(y, m, day) - d).days), y, q))
    _, y, q = min(candidates)
    return f"CY{y}Q{q}"


# ---------------------------------------------------------------- 事实索引与重述处理

@dataclass(frozen=True)
class _Chosen:
    value: float                      # 最新申报的版本（展示用）
    accession: str
    filed: date | None
    restated: bool
    prior_values: tuple[float, ...]
    original_value: float             # 首次申报的版本（推算单季时用，保证同一批申报、口径一致）
    original_accession: str


def _days(start: date, end: date) -> int:
    return (end - start).days + 1


class FactIndex:
    """按（taxonomy:tag, unit）→（start, end）索引，重述时取最新申报的值。"""

    def __init__(self, facts: Iterable[Fact]):
        grouped: dict[tuple[str, str], dict[tuple[date | None, date], list[Fact]]] = defaultdict(lambda: defaultdict(list))
        for f in facts:
            grouped[(f"{f.taxonomy}:{f.tag}", f.unit)][(f.period_start, f.period_end)].append(f)
        self._idx: dict[tuple[str, str], dict[tuple[date | None, date], _Chosen]] = {}
        for key, periods in grouped.items():
            chosen = {}
            for pk, versions in periods.items():
                versions.sort(key=lambda f: (f.filed or date.min, f.accession_number))
                latest, first = versions[-1], versions[0]
                older = [v.value for v in versions[:-1] if v.value != latest.value]
                chosen[pk] = _Chosen(latest.value, latest.accession_number, latest.filed,
                                     restated=bool(older), prior_values=tuple(dict.fromkeys(older)),
                                     original_value=first.value, original_accession=first.accession_number)
            self._idx[key] = chosen

    def get(self, tag: str, unit: str, start: date | None, end: date) -> _Chosen | None:
        return self._idx.get((tag, unit), {}).get((start, end))

    def periods(self, tag: str, unit: str) -> dict[tuple[date | None, date], _Chosen]:
        return self._idx.get((tag, unit), {})


# ---------------------------------------------------------------- 财年日历

def build_fiscal_calendar(facts: list[Fact], report_dates: dict[str, date] | None = None) -> list[FiscalYear]:
    """从 10-K 年度期间推出财年，再从 YTD / 单季期间推出季度期末。"""
    durations = [f for f in facts if f.period_start is not None]

    annual = Counter((f.period_start, f.period_end) for f in durations
                     if f.form in ANNUAL_FORMS and ANNUAL_DAYS[0] <= _days(f.period_start, f.period_end) <= ANNUAL_DAYS[1])
    by_end: dict[date, Counter] = defaultdict(Counter)
    for (s, e), n in annual.items():
        by_end[e][s] += n
    fy_periods = sorted((c.most_common(1)[0][0], e) for e, c in by_end.items() if sum(c.values()) >= 3)

    # 申报自身的报告期末：优先用申报列表，否则用该申报里最晚的期末
    if report_dates is None:
        report_dates = {}
    acc_end: dict[str, date] = dict(report_dates)
    for f in facts:
        if f.accession_number not in report_dates:
            acc_end[f.accession_number] = max(acc_end.get(f.accession_number, date.min), f.period_end)

    years: list[FiscalYear] = []
    for s, e in fy_periods:
        labels = Counter(f.fiscal_year for f in durations
                         if f.form in ANNUAL_FORMS and f.period_end == e and f.fiscal_period == "FY"
                         and f.fiscal_year and acc_end.get(f.accession_number) == e)
        label = labels.most_common(1)[0][0] if labels else e.year

        q_votes: dict[int, Counter] = defaultdict(Counter)
        for f in durations:
            if not (s < f.period_end < e):
                continue
            if f.period_start == s:
                elapsed = _days(s, f.period_end)
            elif QUARTER_DAYS[0] <= _days(f.period_start, f.period_end) <= QUARTER_DAYS[1]:
                elapsed = _days(s, f.period_end)
            else:
                continue
            for k, target in YTD_TARGETS.items():
                if abs(elapsed - target) <= YTD_TOLERANCE:
                    q_votes[k][f.period_end] += 1
        q_ends = tuple(q_votes[k].most_common(1)[0][0] if q_votes[k] else None for k in (1, 2, 3))
        years.append(FiscalYear(label=label, start=s, end=e, quarter_ends=q_ends))  # type: ignore[arg-type]

    # 标签必须唯一；冲突时说明数据异常，退回用期末年份
    if len({y.label for y in years}) != len(years):
        years = [FiscalYear(y.end.year, y.start, y.end, y.quarter_ends) for y in years]

    # 进行中的财年（还没有 10-K）：用 10-Q 期间推出已结束的季度
    if years:
        last = years[-1]
        s = last.end + timedelta(days=1)
        later = [f for f in durations if f.period_end > last.end and f.form not in ANNUAL_FORMS]
        if later:
            q_votes = defaultdict(Counter)
            for f in later:
                if f.period_start == s or (f.period_start > last.end and
                                           QUARTER_DAYS[0] <= _days(f.period_start, f.period_end) <= QUARTER_DAYS[1]):
                    elapsed = _days(s, f.period_end)
                    for k, target in YTD_TARGETS.items():
                        if abs(elapsed - target) <= YTD_TOLERANCE:
                            q_votes[k][f.period_end] += 1
            q_ends = tuple(q_votes[k].most_common(1)[0][0] if q_votes[k] else None for k in (1, 2, 3))
            if q_ends[0] is not None:
                projected_end = s + (last.end - last.start)
                years.append(FiscalYear(last.label + 1, s, projected_end, q_ends, in_progress=True))  # type: ignore[arg-type]
    return years


# ---------------------------------------------------------------- 标准化

@dataclass
class Standardized:
    calendar: list[FiscalYear]
    values: dict[str, dict[Period, StdValue]] = field(default_factory=dict)

    def get(self, concept: str, period: Period) -> StdValue | None:
        return self.values.get(concept, {}).get(period)

    def fiscal_year(self, label: int) -> FiscalYear | None:
        return next((y for y in self.calendar if y.label == label), None)

    def fy_period(self, label: int) -> Period | None:
        y = self.fiscal_year(label)
        return Period("FY", y.label, "FY", y.start, y.end) if y and not y.in_progress else None

    def quarter_period(self, label: int, k: int) -> Period | None:
        y = self.fiscal_year(label)
        if y is None:
            return None
        end = y.q_end(k)
        if end is None:
            return None
        start = y.start if k == 1 else (y.q_end(k - 1) + timedelta(days=1) if y.q_end(k - 1) else None)
        return Period("Q", y.label, f"Q{k}", start, end)

    def instant_period(self, label: int, fiscal_period: str) -> Period | None:
        y = self.fiscal_year(label)
        if y is None:
            return None
        end = y.q_end(4) if fiscal_period in ("FY", "Q4") else y.q_end(int(fiscal_period[1]))
        return Period("I", y.label, "FY" if fiscal_period == "Q4" else fiscal_period, None, end) if end else None

    def quarters(self) -> list[Period]:
        out = []
        for y in self.calendar:
            for k in (1, 2, 3, 4):
                p = self.quarter_period(y.label, k)
                if p:
                    out.append(p)
        return out


class _TagView:
    """一个候选（单个标签或标签之和）在某单位下的期间值。"""

    def __init__(self, index: FactIndex, candidate: tuple[str, ...], unit: str):
        self.tags = candidate
        if len(candidate) == 1 and candidate[0].startswith("-"):
            # 取相反数的 fallback（如 Interest Expense, net 报成负的 InterestIncomeExpenseNonoperatingNet）：
            # 只保留取反后为正的期间（净利息收入的期间不当作利息费用）
            self._data = {
                pk: _Chosen(-c.value, c.accession, c.filed, c.restated, tuple(-x for x in c.prior_values),
                            -c.original_value, c.original_accession)
                for pk, c in index.periods(candidate[0][1:], unit).items() if c.value < 0
            }
        elif len(candidate) == 1:
            self._data = index.periods(candidate[0], unit)
        else:
            parts = [index.periods(t, unit) for t in candidate]
            common = set(parts[0]).intersection(*parts[1:]) if parts else set()
            self._data = {
                pk: _Chosen(sum(p[pk].value for p in parts), ",".join(p[pk].accession for p in parts),
                            max((p[pk].filed for p in parts if p[pk].filed), default=None),
                            any(p[pk].restated for p in parts), (),
                            sum(p[pk].original_value for p in parts),
                            ",".join(p[pk].original_accession for p in parts))
                for pk in common
            }

    def get(self, start: date | None, end: date) -> _Chosen | None:
        return self._data.get((start, end))

    def three_month(self, end: date) -> _Chosen | None:
        for (s, e), v in self._data.items():
            if e == end and s is not None and QUARTER_DAYS[0] <= _days(s, e) <= QUARTER_DAYS[1]:
                return v
        return None


def _accs(*chosen: _Chosen, original: bool = False) -> tuple[str, ...]:
    out: list[str] = []
    for c in chosen:
        for a in (c.original_accession if original else c.accession).split(","):
            if a not in out:
                out.append(a)
    return tuple(out)


def _mk(value: float, period: Period, view: _TagView, method: str, *chosen: _Chosen) -> StdValue:
    restated = any(c.restated for c in chosen)
    prior = tuple(v for c in chosen for v in c.prior_values) if len(chosen) == 1 else ()
    if len(view.tags) > 1 and method == "reported":
        method = "sum_of_tags"
    return StdValue(value, period, view.tags, _accs(*chosen), method, restated, prior)


def _derived(period: Period, view: _TagView, method: str, plus: _Chosen, minus: list[_Chosen],
             minus_values: float = 0.0) -> StdValue:
    """推算单季：所有分量都用首次申报的版本（同一年的那批申报，口径一致）。
    如果之后有重述，restated=True，表示该推算值对应的是重述前的口径。"""
    value = plus.original_value - sum(m.original_value for m in minus) - minus_values
    restated = plus.restated or any(m.restated for m in minus)
    return StdValue(value, period, view.tags, _accs(plus, *minus, original=True), method, restated)


def _flow_values(view: _TagView, std: Standardized, fy: FiscalYear, additive: bool) -> dict[Period, StdValue]:
    out: dict[Period, StdValue] = {}
    fy_p = std.fy_period(fy.label)
    annual = view.get(fy.start, fy.end)
    if annual and fy_p:
        out[fy_p] = _mk(annual.value, fy_p, view, "reported", annual)

    cum: dict[int, _Chosen | None] = {}
    for k in (1, 2, 3):
        e = fy.q_end(k)
        cum[k] = view.get(fy.start, e) if e else None
    cum[4] = annual

    q: dict[int, StdValue] = {}
    for k in (1, 2, 3, 4):
        p = std.quarter_period(fy.label, k)
        if p is None:
            continue
        direct = view.three_month(p.end)
        if direct is not None:
            q[k] = _mk(direct.value, p, view, "reported_3m", direct)
        elif k == 1 and cum[1] is not None:
            q[k] = _mk(cum[1].value, p, view, "reported", cum[1])
        elif not additive:
            continue
        elif k == 4 and annual is not None and cum[3] is not None:
            q[k] = _derived(p, view, "fy_minus_9m", annual, [cum[3]])
        elif k in (2, 3) and cum[k] is not None and cum[k - 1] is not None:
            q[k] = _derived(p, view, "ytd_diff", cum[k], [cum[k - 1]])
        elif cum[k] is not None and all(j in q for j in range(1, k)):
            prev = sum(q[j].value for j in range(1, k))
            method = "fy_minus_q123" if k == 4 else "ytd_minus_quarters"
            q[k] = _derived(p, view, method, cum[k], [], minus_values=prev)
        if k in q:
            out[p] = q[k]
    return out


QUARTER_SUM_TOLERANCE = 0.001   # 季度合计与全年相差超过 0.1% 时标注


def _check_quarter_sum(std: Standardized, label: int, result: dict[Period, StdValue], fy_p: Period) -> None:
    qps = [std.quarter_period(label, k) for k in (1, 2, 3, 4)]
    qs = [result.get(p) for p in qps if p is not None]
    if len(qs) != 4 or any(q is None for q in qs):
        return
    total, annual = sum(q.value for q in qs), result[fy_p].value
    if abs(total - annual) <= QUARTER_SUM_TOLERANCE * max(abs(annual), 1.0):
        return
    note = (f"四个季度合计 {total:,.0f} 与全年 {annual:,.0f} 不一致："
            "全年数值来自较新的申报（重述或会计准则变化），季度数值未全部重述")
    for q in qs:
        result[q.period] = StdValue(q.value, q.period, q.tags, q.accessions, q.method, q.restated,
                                    q.prior_values, note)


def standardize(facts: list[Fact], report_dates: dict[str, date] | None = None,
                concepts: dict[str, ConceptDef] | None = None) -> Standardized:
    concepts = concepts or load_concepts()
    facts = [f for f in facts if f.form in STATEMENT_FORMS]
    std = Standardized(calendar=build_fiscal_calendar(facts, report_dates))
    index = FactIndex(facts)

    for cid, c in concepts.items():
        cands = c.candidates
        if c.fallback_from is not None and any(index.periods(t, c.unit) for t in c.absent_guard):
            cands = cands[:c.fallback_from]
        views = [_TagView(index, cand, c.unit) for cand in cands]
        result: dict[Period, StdValue] = {}
        for fy in std.calendar:
            if c.kind == "instant":
                for fp in ("Q1", "Q2", "Q3", "FY"):
                    p = std.instant_period(fy.label, fp)
                    if p is None:
                        continue
                    for v in views:
                        hit = v.get(None, p.end)
                        if hit is not None:
                            result[p] = _mk(hit.value, p, v, "reported", hit)
                            break
            else:
                fy_p = std.fy_period(fy.label)
                # 全年：在所有候选标签中取最新申报的值（公司换标签重述时，例如新收入准则，取重述后的）
                if fy_p is not None:
                    hits = [(v.get(fy.start, fy.end), i) for i, v in enumerate(views)]
                    hits = [(h, i) for h, i in hits if h is not None]
                    if hits:
                        h, i = max(hits, key=lambda x: (x[0].filed or date.min, -x[1]))
                        result[fy_p] = _mk(h.value, fy_p, views[i], "reported", h)
                # 单季：同一财年内尽量只用一个标签（覆盖期间最多的，平手按优先级），剩余缺口再用其他候选补
                per_view = [_flow_values(v, std, fy, c.additive) for v in views]
                order = sorted(range(len(views)), key=lambda i: (-len(per_view[i]), i))
                for i in order:
                    for p, val in per_view[i].items():
                        if p.period_type == "Q":
                            result.setdefault(p, val)
                if fy_p is not None and c.additive and fy_p in result:
                    _check_quarter_sum(std, fy.label, result, fy_p)
        std.values[cid] = result

    _add_ttm(std, concepts)
    return std


def _add_ttm(std: Standardized, concepts: dict[str, ConceptDef]) -> None:
    quarters = std.quarters()
    for cid, c in concepts.items():
        series = std.values[cid]
        for i, p in enumerate(quarters):
            ttm_p = Period("TTM", p.fiscal_year, p.fiscal_period, None, p.end)
            if c.kind == "instant":
                inst = std.instant_period(p.fiscal_year, "FY" if p.fiscal_period == "Q4" else p.fiscal_period)
                v = series.get(inst) if inst else None
                if v:
                    series[ttm_p] = StdValue(v.value, ttm_p, v.tags, v.accessions, v.method, v.restated, v.prior_values)
                continue
            if p.fiscal_period == "Q4":
                fy_v = series.get(std.fy_period(p.fiscal_year))  # type: ignore[arg-type]
                if fy_v is not None:
                    series[ttm_p] = StdValue(fy_v.value, ttm_p, fy_v.tags, fy_v.accessions, "fy",
                                             fy_v.restated, fy_v.prior_values)
                    continue
            if not c.additive or i < 3:
                continue
            last4 = quarters[i - 3:i + 1]
            # 4 个季度必须首尾相接（中间没有缺季度）
            if any((b.start is None) or (a.end + timedelta(days=1) != b.start) for a, b in zip(last4, last4[1:])):
                continue
            vals = [series.get(q) for q in last4]
            if any(v is None for v in vals):
                continue
            tags = tuple(dict.fromkeys(t for v in vals for t in v.tags))
            accs = tuple(dict.fromkeys(a for v in vals for a in v.accessions))
            series[ttm_p] = StdValue(sum(v.value for v in vals), ttm_p, tags, accs, "sum_4q",
                                     any(v.restated for v in vals))
