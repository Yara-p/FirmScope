"""从测试夹具里的真实申报（tests/fixtures/stage3/*_filings.json）算出风险条目第二轮语义配对要用的 embedding，
存成 tests/fixtures/stage3/risk_embeddings.json，供测试重放（测试不连接 Ollama）。

只存第一轮文字匹配后剩下的条目（第二轮只会对这些条目调用 embedding）。

    .venv\\Scripts\\python scripts/make_embedding_fixture.py
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.analysis.risk_factors import embed_text, is_full_list, match_risks, split_risks  # noqa: E402
from app.llm.embeddings import ollama_embed, settings  # noqa: E402

DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "stage3"


def key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def pairs(d: dict) -> list[tuple[list, list, bool]]:
    fs = d["filings"]
    def risks(f, part=None):
        s = next((s for s in f["sections"] if s["item"] == "1A" and (part is None or s["part"] == part)), None)
        return split_risks(s["paragraphs"]) if s else []
    ks = [f for f in fs if f["form"] == "10-K"]
    qs = [f for f in fs if f["form"] == "10-Q"]
    out = [(risks(ks[0]), risks(ks[1]), True)]
    for q in qs:
        rq = risks(q, "II")
        out.append((rq, out[0][0], is_full_list(rq, out[0][0])))
    return out


def main() -> None:
    cfg = settings()
    model, prefix = cfg.get("model", "nomic-embed-text"), cfg.get("prefix", "clustering: ")
    texts: dict[str, str] = {}
    for p in sorted(DIR.glob("*_filings.json")):
        for new, old, full in pairs(json.loads(p.read_text(encoding="utf-8"))):
            ms = match_risks(new, old, full_list=full)
            for b in [m.new for m in ms if m.status == "new"] + [m.old for m in ms if m.status == "removed"]:
                t = embed_text(b)
                texts[key(t)] = t
            # 10-Q 只列更新条目时，旧条目没有 removed，但第二轮仍会拿未配上的旧条目做候选
            if not full:
                used = {m.old.seq for m in ms if m.old}
                for b in old:
                    if b.seq not in used:
                        texts[key(embed_text(b))] = embed_text(b)
    keys = list(texts)
    vecs = ollama_embed([prefix + texts[k] for k in keys], model)
    out = {"model": model, "prefix": prefix,
           "vectors": {k: [round(x, 6) for x in v] for k, v in zip(keys, vecs)}}
    (DIR / "risk_embeddings.json").write_text(json.dumps(out), encoding="utf-8")
    print(f"已写入 {len(keys)} 条向量 → {DIR / 'risk_embeddings.json'}")


if __name__ == "__main__":
    main()
