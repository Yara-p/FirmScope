"""风险条目第二轮语义配对（本地 embedding）：真实申报 + 录制的真实 nomic-embed-text 向量。"""

from collections import Counter

from sqlalchemy import select

from app.analysis.risk_factors import match_risks, semantic_pairs, split_risks, thresholds
from app.llm import embeddings as em
from app.models import EmbeddingCache
from tests.stage3_data import fixture_embedder, section_paragraphs


def _pair(ticker, i, j, part=None):
    return split_risks(section_paragraphs(ticker, i, "1A", part=part)), split_risks(section_paragraphs(ticker, j, "1A"))


def test_msft_reworded_and_split_risks_are_paired():
    new, old = _pair("MSFT", 0, 1)
    plain = Counter(m.status for m in match_risks(new, old))
    ms = match_risks(new, old, embedder=fixture_embedder)
    sem = {(m.new.heading[:30], m.old.heading[:30]) for m in ms if m.method == "embedding"}
    assert ("Our success depends on our abi", "Our focus on cloud-based and A") in sem
    assert ("We may experience outages, dis", "We may have excessive outages,") in sem
    c = Counter(m.status for m in ms)
    assert c["removed"] == 0 and c["new"] == plain["new"] - 2
    # 拆分出来的另一半维持“新增”
    still_new = {m.new.heading[:30] for m in ms if m.status == "new"}
    assert "We may be unable to develop an" in still_new and "Our cloud and AI strategy requ" in still_new
    assert all(m.status == "modified" and m.semantic_similarity >= thresholds()["embedding_same_topic"]
               for m in ms if m.method == "embedding")


def test_genuinely_new_risks_stay_new():
    # AAPL 新增的 AI 风险、MSFT 10-Q 新增的条目：语义上最近的旧条目也不够近，维持“新增”
    for new, old in (_pair("AAPL", 0, 1), _pair("MSFT", 2, 0, part="II")):
        plain = match_risks(new, old)
        ms = match_risks(new, old, embedder=fixture_embedder)
        assert [m.status for m in ms] == [m.status for m in plain]


def test_unavailable_embedding_falls_back_to_text_matching():
    new, old = _pair("MSFT", 0, 1)
    assert [m.status for m in match_risks(new, old, embedder=lambda texts: None)] == \
           [m.status for m in match_risks(new, old)]


def test_requires_threshold_and_mutual_best():
    th = {"embedding_same_topic": 0.88}
    a1, a2 = split_risks(section_paragraphs("MSFT", 0, "1A"))[:2]
    (b1,) = split_risks(section_paragraphs("MSFT", 1, "1A"))[:1]
    # 两个新条目都接近同一个旧条目：只配较近的一个
    pairs = semantic_pairs([a1, a2], [b1], lambda t: [[0.9, 0.436], [1.0, 0.0], [1.0, 0.0]], th)
    assert [(x.seq, y.seq) for x, y, _ in pairs] == [(a2.seq, b1.seq)]
    # 低于阈值：不配
    assert semantic_pairs([a1], [b1], lambda t: [[1.0, 0.0], [0.8, 0.6]], th) == []


def test_cached_embedder_computes_each_text_once(db_session):
    calls = []

    def backend(texts, model):
        calls.append(list(texts))
        return [[float(len(t)), 1.0] for t in texts]

    embed = em.cached_embedder(db_session, model="m", prefix="p: ", backend=backend)
    v1 = embed(["a", "bb", "a"])
    v2 = embed(["bb"])
    assert calls == [["p: a", "p: bb"]] and v1[0] == v1[2] and v2[0] == v1[1]
    assert len(db_session.execute(select(EmbeddingCache)).scalars().all()) == 2
