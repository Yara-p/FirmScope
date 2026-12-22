"""风险因素与变化合并（用户 2026-12-03）：10-Q 变化挂到对应的 10-K 条目，10-Q 新增单独加入。
只测合并逻辑，条目内容是结构占位，不含财务数字。"""

from app.analysis.research import merge_risks


def entry(item_id, status, prior=None, change=None, title=None):
    return {"item_id": item_id, "prior_item_id": prior, "status": status, "status_label": status,
            "change": change, "title": title or f"t{item_id}", "category": "c"}


def test_merge_attaches_quarter_changes():
    annual = {"items": [entry(1, "continued", 101), entry(2, "new"), entry(None, "removed", 103)]}
    quarterly = {"filing": {"form": "10-Q"}, "items": [
        entry(11, "intensified", 1, change="措辞加重"),
        entry(12, "new", None, title="q-new"),
        entry(13, "softened", 999),          # 对不上 10-K 条目：不加入
    ]}
    out = merge_risks(annual, quarterly)
    assert len(out) == 4
    assert out[0]["quarter"]["status"] == "intensified" and out[0]["quarter"]["change"] == "措辞加重"
    assert "quarter" not in out[1] and "quarter" not in out[2]
    added = out[3]
    assert added["title"] == "q-new" and added["status"] == "continued" and added["quarter"]["status"] == "new"
    # 不修改原来的 annual 列表
    assert "quarter" not in annual["items"][0]


def test_merge_without_quarterly():
    annual = {"items": [entry(1, "new")]}
    assert merge_risks(annual, None) == annual["items"]
