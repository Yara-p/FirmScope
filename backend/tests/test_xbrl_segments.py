"""业务板块的 XBRL 维度解析：真实实例（截取）。数值断言只检查结构关系（加总 = 合并 Revenue），不写死数字。"""

from datetime import date

from app.pipeline import xbrl_segments as xs
from tests.stage3_data import instance_bytes, labels, raw


def _period(t: str) -> date:
    return date.fromisoformat(raw(t)["filings"][0]["report_date"])


def _total(inst: xs.Instance, concept: str, end: date) -> float:
    return next(f.value for f in inst.facts if f.concept == concept and f.axis is None and f.end == end and xs._annual(f))


def test_msft_primary_is_reportable_segments_with_operating_income():
    inst = xs.parse_instance(instance_bytes("MSFT"))
    end = _period("MSFT")
    chosen = dict(xs.choose(inst, end))
    seg = chosen["primary"]
    assert seg.axis == xs.SEGMENT_AXIS and seg.complete and len(seg.members) == 3
    assert abs(sum(seg.revenue[m][end].value for m in seg.members) - _total(inst, seg.revenue_concept, end)) < 1
    assert all(end in seg.operating_income[m] for m in seg.members)
    assert "product" in chosen and chosen["product"].complete
    names = {xs.member_label(m, labels("MSFT")) for m in chosen["product"].members}
    assert "Microsoft 365 Commercial Products and Cloud Services" in names   # terseLabel


def test_aapl_primary_is_product_over_region():
    """用户 2026-12-03：分部不明确时 product 优先于 region。"""
    inst = xs.parse_instance(instance_bytes("AAPL"))
    end = _period("AAPL")
    chosen = xs.choose(inst, end)
    role, prod = chosen[0]
    assert role == "primary" and prod.axis == xs.PRODUCT_AXIS and prod.complete
    # 汇总成员（ProductMember）不会和明细同时出现
    assert "us-gaap:ProductMember" not in prod.members
    assert abs(sum(prod.revenue[m][end].value for m in prod.members) - _total(inst, prod.revenue_concept, end)) < 1
    assert any(r == "geography" for r, _ in chosen)


def test_partition_prefers_most_granular():
    vals = {"a:X": 2.0, "a:Y": 3.0, "us-gaap:ProductMember": 5.0, "us-gaap:ServiceMember": 4.0}
    assert sorted(xs.partition(vals, 9.0)) == ["a:X", "a:Y", "us-gaap:ServiceMember"]
    assert xs.partition(vals, 100.0) is None


def test_dei_auditor_from_instance():
    for t in ("MSFT", "AAPL"):
        dei = xs.parse_instance(instance_bytes(t)).dei
        assert dei.get("AuditorName") and dei.get("AuditorFirmId")
