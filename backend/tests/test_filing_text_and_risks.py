"""申报切分、粗体标题识别、风险条目切分与年度匹配：全部用真实申报（tests/fixtures/stage3）。"""

from collections import Counter

from app.analysis.risk_factors import is_full_list, match_risks, split_risks
from app.pipeline.filing_text import bold_blocks, split_paragraphs, text_fragment
from tests.stage3_data import DIR, raw, section_paragraphs


def test_bold_detection_on_real_html():
    info = bold_blocks((DIR / "msft_1a_snippet.html").read_text(encoding="utf-8"))
    assert any(t.startswith("We face intense competition across all markets") for t in info.full)
    assert "Competition in the technology sector" in info.full
    assert "STRATEGIC AND COMPETITIVE RISKS" not in info.full        # 下划线，不是粗体
    # 标题写在段首的粗体句
    assert any(v.startswith("Our cloud and AI strategy requires substantial investments") for v in info.leads.values())


def test_split_paragraphs_merges_bullets_and_drops_page_noise():
    info = bold_blocks("<p><b>Heading sentence that is long enough.</b></p>")
    paras = split_paragraphs("Heading sentence that is long enough.\n\nPART I\n\nItem 1A\n\n•\n\nBullet text here.\n\n12", info)
    assert [p["text"] for p in paras] == ["Heading sentence that is long enough.", "• Bullet text here."]
    assert paras[0]["bold"] and [p["n"] for p in paras] == [1, 2]


def test_text_fragment_link():
    assert text_fragment("Our competitors range in size from diversified global companies") == \
        "#:~:text=Our%20competitors%20range%20in%20size%20from%20diversified%20global"


def test_real_filings_have_needed_items():
    for t in ("MSFT", "AAPL"):
        latest = raw(t)["filings"][0]
        items = {s["item"] for s in latest["sections"]}
        assert {"1", "1A", "7", "8", "9"} <= items
        for s in latest["sections"]:
            assert [p["n"] for p in s["paragraphs"]] == list(range(1, len(s["paragraphs"]) + 1))


def test_split_risks_real_10k():
    msft = split_risks(section_paragraphs("MSFT", 0, "1A"))
    aapl = split_risks(section_paragraphs("AAPL", 0, "1A"))
    assert len(msft) >= 20 and len(aapl) >= 25
    assert msft[0].heading.startswith("We face intense competition")
    assert msft[0].category == "STRATEGIC AND COMPETITIVE RISKS"
    assert aapl[0].category == "Macroeconomic and Industry Risks"
    for blocks in (msft, aapl):
        assert all(b.heading.endswith(".") for b in blocks)
        # 条目首尾相接、不重叠
        assert all(a.para_end < b.para_start for a, b in zip(blocks, blocks[1:]))


def test_match_risks_real_years():
    new = split_risks(section_paragraphs("MSFT", 0, "1A"))
    old = split_risks(section_paragraphs("MSFT", 1, "1A"))
    ms = match_risks(new, old)
    c = Counter(m.status for m in ms)
    assert c["continued"] + c["modified"] + c["new"] == len(new)
    assert c["continued"] + c["modified"] + c["removed"] == len(old)
    assert c["continued"] >= 1 and c["modified"] >= 1
    # 同一条目不会被匹配两次
    assert len({m.old.seq for m in ms if m.old and m.new}) == sum(1 for m in ms if m.old and m.new)


def test_10q_full_relist_detection():
    k = split_risks(section_paragraphs("MSFT", 0, "1A"))
    q = split_risks(section_paragraphs("MSFT", 2, "1A", part="II"))
    assert is_full_list(q, k)            # MSFT 的 10-Q 完整重列风险因素
