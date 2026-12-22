"""本地 embedding（Ollama /api/embed，SPEC 6.1：风险条目年度去重和对比用本地模型）。

- 结果按（模型、文本哈希）缓存到 embedding_cache，同一段文本只算一次（原则 4）。
- nomic-embed-text 要求任务前缀；对称的相似度比较用 "clustering: "。
- Ollama 没开或没装模型时抛 EmbeddingUnavailable，调用方退回纯文本相似度，不中断流水线。
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Sequence

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings, load_yaml_config
from app.models import EmbeddingCache

Embedder = Callable[[Sequence[str]], list[list[float]]]


class EmbeddingUnavailable(Exception):
    pass


def settings() -> dict:
    return load_yaml_config("llm_routing").get("embedding") or {}


def _hash(model: str, text: str) -> str:
    return hashlib.sha256(f"{model}\n{text}".encode("utf-8")).hexdigest()


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def ollama_embed(texts: Sequence[str], model: str, post: Callable = httpx.post) -> list[list[float]]:
    url = f"{get_settings().ollama_base_url.rstrip('/')}/api/embed"
    try:
        r = post(url, json={"model": model, "input": list(texts), "truncate": True},
                 timeout=float(settings().get("timeout_seconds", 300)))
    except httpx.HTTPError as e:
        raise EmbeddingUnavailable(f"连不上 Ollama（{url}）：{e}") from e
    if r.status_code != 200:
        raise EmbeddingUnavailable(f"Ollama embed 返回 {r.status_code}：{r.text[:200]}")
    vecs = r.json().get("embeddings") or []
    if len(vecs) != len(texts):
        raise EmbeddingUnavailable("Ollama embed 返回的向量数与输入不一致")
    return vecs


def cached_embedder(session: Session, *, model: str | None = None, prefix: str | None = None,
                    backend: Callable[[Sequence[str], str], list[list[float]]] = ollama_embed) -> Embedder:
    cfg = settings()
    model = model or cfg.get("model", "nomic-embed-text")
    prefix = cfg.get("prefix", "clustering: ") if prefix is None else prefix

    def embed(texts: Sequence[str]) -> list[list[float]]:
        full = [prefix + t for t in texts]
        hashes = [_hash(model, t) for t in full]
        have = {r.text_hash: r.vector for r in session.execute(
            select(EmbeddingCache).where(EmbeddingCache.model == model, EmbeddingCache.text_hash.in_(hashes))
        ).scalars()}
        todo = [(h, t) for h, t in zip(hashes, full) if h not in have]
        if todo:
            # 同一批里重复的文本只算一次
            uniq = dict(todo)
            vecs = backend(list(uniq.values()), model)
            for h, v in zip(uniq, vecs):
                have[h] = v
                session.add(EmbeddingCache(model=model, text_hash=h, vector=v))
            session.flush()
        return [have[h] for h in hashes]

    return embed
