"""红旗检测（SPEC 第 10 节）：全部是确定性规则，阈值读 config/thresholds.yaml 的 red_flags。

输入是按财年组织的指标值（FySeries），来自 metric_values 表或 compute_all 的结果；
每条规则输出状态（警示 / 关注 / 正常 / 暂无数据）、一句文字说明和用到的数值（带出处）。
文本类规则（更换审计师、going concern、指引未达成）在 text_flags.py，由调用方传入 text_results；
不传时返回“暂无数据”，不做推测。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from app.config import load_yaml_config

ALERT, WATCH, OK, NOT_APPLICABLE, UNAVAILABLE = "alert", "watch", "ok", "not_applicable", "unavailable"
STATUS_LABELS = {ALERT: "警示", WATCH: "关注", OK: "正常", NOT_APPLICABLE: "不适用", UNAVAILABLE: "暂无数据"}


@dataclass(frozen=True)
class Cell:
    """某指标某财年的值；value 为空时 reason 必有。"""

    value: float | None
    reason: str | None = None
    inputs: dict[str, Any] | None = None
    period_end: str | None = None


class FySeries:
    """metric_id → 财年 → Cell。只放 FY 口径。"""

    def __init__(self, cells: dict[str, dict[int, Cell]]):
        self.cells = cells

    @classmethod
    def from_rows(cls, rows: Iterable[Any]) -> FySeries:
        """rows 需有 metric_id、fiscal_year、value、unavailable_reason、inputs、period_end 属性。"""
        cells: dict[str, dict[int, Cell]] = {}
        for r in rows:
            pe = r.period_end.isoformat() if hasattr(r.period_end, "isoformat") else r.period_end
            cells.setdefault(r.metric_id, {})[r.fiscal_year] = Cell(r.value, r.unavailable_reason, r.inputs, pe)
        return cls(cells)

    def get(self, metric_id: str, fy: int) -> Cell:
        c = self.cells.get(metric_id, {}).get(fy)
        return c if c is not None else Cell(None, f"缺少 {metric_id}（FY{fy}）")

    def latest_year(self, metric_id: str = "revenue") -> int | None:
        years = [y for y, c in self.cells.get(metric_id, {}).items() if c.value is not None]
        return max(years) if years else None


@dataclass
class Evidence:
    metric_id: str
    fiscal_year: int
    value: float | None
    unavailable_reason: str | None
    inputs: dict[str, Any] | None
    period_end: str | None

    @classmethod
    def of(cls, s: FySeries, metric_id: str, fy: int) -> Evidence:
        c = s.get(metric_id, fy)
        return cls(metric_id, fy, c.value, c.reason, c.inputs, c.period_end)


@dataclass
class FlagResult:
    id: str
    name: str
    rule: str                     # 规则文字（含当前阈值）
    status: str
    summary: str                  # 状态的文字说明
    as_of_fiscal_year: int | None
    evidence: list[Evidence] = field(default_factory=list)
    source: str = "sec_xbrl"      # sec_xbrl / text_extraction（阶段 3）
    citations: list[dict[str, Any]] = field(default_factory=list)   # 文本类规则的出处（申报、Item、段落）

    @property
    def status_label(self) -> str:
        return STATUS_LABELS[self.status]


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _pp(x: float) -> str:
    return f"{x * 100:+.1f} 个百分点"


# ---------------------------------------------------------------- 规则

def _growth_gap_rule(flag_id: str, name: str, item_metric: str, item_name: str, threshold_key: str,
                     materiality_key: str | None = None):
    """X 增速 − 营收增速 > 阈值：最新财年超过 → 警示；仅上一财年超过 → 关注。

    materiality_key：期末余额 / 营收低于该比例时基数太小，增速没有意义，只展示数据、状态为“不适用”。
    """

    def rule(s: FySeries, fy: int, th: dict[str, Any]) -> FlagResult:
        gap_th = float(th[threshold_key])
        text = f"{item_name}同比增速比 Revenue 同比增速高出 {gap_th * 100:.0f} 个百分点以上（FY 口径，期末余额）"
        mat_th = float(th[materiality_key]) if materiality_key else None
        if mat_th is not None:
            text += f"；{item_name.strip()} / Revenue 低于 {mat_th * 100:.0f}% 时不适用"
        evidence = [Evidence.of(s, m, y) for y in (fy, fy - 1) for m in (item_metric, "revenue_yoy")]

        def gap(y: int) -> tuple[float | None, str | None]:
            a, r = s.get(item_metric, y), s.get("revenue_yoy", y)
            if a.value is None:
                return None, a.reason
            if r.value is None:
                return None, r.reason
            return a.value - r.value, None

        g, why = gap(fy)
        if g is None:
            return FlagResult(flag_id, name, text, UNAVAILABLE, f"无法判断：{why}", fy, evidence)
        a, r = s.get(item_metric, fy).value, s.get("revenue_yoy", fy).value
        detail = f"FY{fy} {item_name}增速 {_pct(a)}，Revenue 增速 {_pct(r)}，差 {_pp(g)}"
        if mat_th is not None:
            bal = (s.get(item_metric, fy).inputs or {}).get("current", {}).get("value")
            rev = s.get("revenue", fy).value
            evidence.append(Evidence.of(s, "revenue", fy))
            if bal is None or not rev or rev <= 0:
                return FlagResult(flag_id, name, text, UNAVAILABLE,
                                  f"无法判断重要性：缺少期末{item_name.strip()}或 Revenue（FY{fy}）", fy, evidence)
            share = bal / rev
            if share < mat_th:
                return FlagResult(flag_id, name, text, NOT_APPLICABLE,
                                  f"FY{fy} 期末 {item_name.strip()} 仅占 Revenue 的 {_pct(share)}，低于重要性门槛 "
                                  f"{mat_th * 100:.0f}%，基数太小，不判断（{detail}）", fy, evidence)
            detail += f"；期末 {item_name.strip()} 占 Revenue {_pct(share)}"
        if g > gap_th:
            return FlagResult(flag_id, name, text, ALERT, f"{detail}，超过阈值", fy, evidence)
        g_prev, _ = gap(fy - 1)
        if g_prev is not None and g_prev > gap_th:
            return FlagResult(flag_id, name, text, WATCH,
                              f"{detail}；但上一财年差 {_pp(g_prev)}，超过阈值", fy, evidence)
        return FlagResult(flag_id, name, text, OK, f"{detail}，未超过阈值", fy, evidence)

    return rule


def _streak(s: FySeries, fy: int, cond: Callable[[int], bool | None], max_years: int = 30) -> tuple[int, str | None]:
    """从 fy 往前数连续满足 cond 的年数；cond 返回 None 表示该年缺数据，停止计数。"""
    n = 0
    for y in range(fy, fy - max_years, -1):
        ok = cond(y)
        if ok is None:
            return n, f"FY{y} 缺数据"
        if not ok:
            return n, None
        n += 1
    return n, None


def _ocf_below_ni(s: FySeries, fy: int, th: dict[str, Any]) -> FlagResult:
    years = int(th["ocf_below_net_income_years"])
    name = "Operating Cash Flow 长期低于 Net Income"
    text = f"Operating Cash Flow < Net Income 连续 {years} 个财年以上 → 警示；连续 1 年起 → 关注"

    def cond(y: int) -> bool | None:
        ocf, ni = s.get("operating_cash_flow", y).value, s.get("net_income", y).value
        return None if ocf is None or ni is None else ocf < ni

    evidence = [Evidence.of(s, m, y) for y in range(fy, fy - max(years, 2), -1)
                for m in ("operating_cash_flow", "net_income")]
    if cond(fy) is None:
        c = s.get("operating_cash_flow", fy)
        why = c.reason if c.value is None else s.get("net_income", fy).reason
        return FlagResult("ocf_below_net_income", name, text, UNAVAILABLE, f"无法判断：{why}", fy, evidence)
    n, gap_note = _streak(s, fy, cond)
    ocf, ni = s.get("operating_cash_flow", fy).value, s.get("net_income", fy).value
    detail = f"FY{fy} OCF / Net Income = {ocf / ni:.2f}x" if ni and ni > 0 else f"FY{fy} Net Income ≤ 0"
    if n >= years:
        status, summary = ALERT, f"已连续 {n} 个财年 OCF 低于 Net Income（{detail}）"
    elif n >= 1:
        status, summary = WATCH, f"连续 {n} 个财年 OCF 低于 Net Income，未达 {years} 年（{detail}）"
    else:
        status, summary = OK, f"FY{fy} OCF 不低于 Net Income（{detail}）"
    if gap_note and n:
        summary += f"；更早年份{gap_note}，连续年数可能更长"
    return FlagResult("ocf_below_net_income", name, text, status, summary, fy, evidence)


def _shares_rising(s: FySeries, fy: int, th: dict[str, Any]) -> FlagResult:
    years = int(th["diluted_shares_rising_years"])
    name = "Diluted Shares 持续上升"
    text = f"Diluted Shares 同比上升连续 {years} 个财年以上 → 警示；连续 1 年起 → 关注（回购不足以抵消增发）"

    def cond(y: int) -> bool | None:
        v = s.get("diluted_shares_change", y).value
        return None if v is None else v > 0

    evidence = [Evidence.of(s, "diluted_shares_change", y) for y in range(fy, fy - years, -1)]
    if cond(fy) is None:
        return FlagResult("diluted_shares_rising", name, text, UNAVAILABLE,
                          f"无法判断：{s.get('diluted_shares_change', fy).reason}", fy, evidence)
    n, gap_note = _streak(s, fy, cond)
    chg = s.get("diluted_shares_change", fy).value
    detail = f"FY{fy} Diluted Shares 同比 {chg * 100:+.2f}%"
    if n >= years:
        status, summary = ALERT, f"已连续 {n} 个财年上升（{detail}）"
    elif n >= 1:
        status, summary = WATCH, f"连续 {n} 个财年上升，未达 {years} 年（{detail}）"
    else:
        status, summary = OK, f"未上升（{detail}）"
    if gap_note and n:
        summary += f"；更早年份{gap_note}"
    return FlagResult("diluted_shares_rising", name, text, status, summary, fy, evidence)


def _goodwill(s: FySeries, fy: int, th: dict[str, Any]) -> FlagResult:
    lookback = int(th["goodwill_impairment_lookback_years"])
    name = "Goodwill Impairment / Goodwill 占比"
    text = (f"近 {lookback} 个财年出现 Goodwill Impairment → 关注；"
            "Goodwill / Total Assets 无通用阈值，只展示数值（阶段 5 起看同行百分位）")
    years = list(range(fy, fy - lookback, -1))
    evidence = [Evidence.of(s, "goodwill_impairment", y) for y in years] + [Evidence.of(s, "goodwill_to_assets", fy)]
    ratio = s.get("goodwill_to_assets", fy)
    ratio_text = (f"FY{fy} Goodwill / Total Assets = {_pct(ratio.value)}" if ratio.value is not None
                  else f"Goodwill / Total Assets 暂无数据（{ratio.reason}）")

    impaired = [(y, s.get("goodwill_impairment", y).value) for y in years
                if (s.get("goodwill_impairment", y).value or 0) > 0]
    if impaired:
        parts = "、".join(f"FY{y} ${v / 1e9:.2f}B" for y, v in impaired)
        return FlagResult("goodwill", name, text, WATCH, f"出现 Goodwill Impairment：{parts}；{ratio_text}", fy, evidence)
    reported_zero = [y for y in years if s.get("goodwill_impairment", y).value == 0]
    missing = [y for y in years if s.get("goodwill_impairment", y).value is None]
    parts = []
    if reported_zero:
        parts.append("、".join(f"FY{y}" for y in reported_zero) + " 申报为 0")
    if missing:
        parts.append("、".join(f"FY{y}" for y in missing) + " 未申报该科目（公司通常只在发生减值时申报）")
    return FlagResult("goodwill", name, text, OK,
                      f"近 {lookback} 个财年 XBRL 中未发现 Goodwill Impairment：{'；'.join(parts)}；{ratio_text}", fy, evidence)


XBRL_RULES: list[Callable[[FySeries, int, dict[str, Any]], FlagResult]] = [
    _growth_gap_rule("ar_vs_revenue", "Accounts Receivable 增速快于 Revenue", "accounts_receivable_yoy", "Accounts Receivable ",
                     "ar_growth_minus_revenue_growth"),
    _growth_gap_rule("inventory_vs_revenue", "Inventory 增速快于 Revenue", "inventory_yoy", "Inventory ",
                     "inventory_growth_minus_revenue_growth", "inventory_materiality_min_ratio"),
    _ocf_below_ni,
    _goodwill,
    _shares_rising,
]

TEXT_RULES = [
    ("auditor_change", "更换审计师", "近期申报中出现更换审计师（8-K Item 4.01 / 10-K Item 9）"),
    ("going_concern", "持续经营（going concern）提示", "审计意见或附注中出现 going concern 疑虑"),
]
TEXT_PENDING = "暂无数据：尚未抽取申报文本"


def thresholds() -> dict[str, Any]:
    return load_yaml_config("thresholds")["red_flags"]


def evaluate(s: FySeries, as_of_fy: int | None = None, th: dict[str, Any] | None = None,
             text_results: list[FlagResult] | None = None) -> list[FlagResult]:
    """按最新完整财年（或指定财年）评估所有红旗规则。"""
    th = th or thresholds()
    fy = as_of_fy if as_of_fy is not None else s.latest_year()
    results: list[FlagResult] = []
    for rule in XBRL_RULES:
        if fy is None:
            continue
        results.append(rule(s, fy, th))
    if fy is None:
        results = [FlagResult(fid, name, "", UNAVAILABLE, "无法判断：没有任何财年的 Revenue 数据", None)
                   for fid, name in (("ar_vs_revenue", "Accounts Receivable 增速快于 Revenue"),
                                     ("inventory_vs_revenue", "Inventory 增速快于 Revenue"),
                                     ("ocf_below_net_income", "Operating Cash Flow 长期低于 Net Income"),
                                     ("goodwill", "Goodwill Impairment / Goodwill 占比"),
                                     ("diluted_shares_rising", "Diluted Shares 持续上升"))]
    if text_results is not None:
        return results + list(text_results)
    for fid, name, rule_text in TEXT_RULES:
        results.append(FlagResult(fid, name, rule_text, UNAVAILABLE, TEXT_PENDING, fy, source="text_extraction"))
    return results
