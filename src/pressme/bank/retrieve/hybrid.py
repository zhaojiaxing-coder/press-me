"""混合检索的融合与去重。

规格见 question-bank「混合检索接口」：
- 两通道各取 top 50，按 `score(d) = Σ 1/(k + rank_i(d))`（k=60）融合；
- 同题不同源按 `content_hash` 去重（保留融合分最高的记录，合并来源）；
- 向量通道缺席（题目未嵌入 / 服务不可用）时退化为纯 BM25，并标记 `degraded`。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from pressme.bank.retrieve.bm25 import Bm25Index, Doc, Hit

RRF_K = 60


@dataclass(frozen=True)
class Candidate:
    """参与融合的一条库记录。"""

    id: int
    content_hash: str
    source: str
    text: str


@dataclass(frozen=True)
class FusedHit:
    id: int
    score: float
    channels: tuple[str, ...]
    sources: tuple[str, ...]


@dataclass(frozen=True)
class RankResult:
    hits: tuple[FusedHit, ...]
    degraded: bool
    degraded_reason: str | None = None
    notes: tuple[str, ...] = field(default_factory=tuple)


def rank(
    candidates: Sequence[Candidate],
    query: str,
    *,
    vector_scores: dict[int, float] | None = None,
    limit: int = 20,
    top_k: int = 50,
) -> RankResult:
    """BM25 ∥ 向量 → RRF 融合 → content_hash 去重。"""
    if not candidates:
        return RankResult(hits=(), degraded=vector_scores is None, degraded_reason="空候选集")

    by_id = {item.id: item for item in candidates}
    bm25_hits = Bm25Index([Doc(id=item.id, text=item.text) for item in candidates]).search(
        query, limit=top_k
    )

    notes: list[str] = []
    if vector_scores:
        vector_hits = [
            Hit(id=doc_id, score=score)
            for doc_id, score in sorted(vector_scores.items(), key=lambda kv: -kv[1])[:top_k]
            if doc_id in by_id
        ]
    else:
        vector_hits = []
        notes.append("向量通道无结果，退化为纯 BM25")

    fused = _rrf([bm25_hits, vector_hits])
    deduped = _dedupe(fused, by_id)
    return RankResult(
        hits=tuple(deduped[:limit]),
        degraded=not vector_hits,
        degraded_reason=None if vector_hits else "向量通道不可用",
        notes=tuple(notes),
    )


def _rrf(channels: Sequence[Sequence[Hit]], k: int = RRF_K) -> list[FusedHit]:
    scores: dict[int, float] = {}
    tags: dict[int, list[str]] = {}
    names = ("bm25", "vector")

    for name, hits in zip(names, channels, strict=True):
        for rank_index, hit in enumerate(hits, start=1):
            scores[hit.id] = scores.get(hit.id, 0.0) + 1.0 / (k + rank_index)
            tags.setdefault(hit.id, []).append(name)

    ordered = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    return [
        FusedHit(id=doc_id, score=score, channels=tuple(tags.get(doc_id, ())), sources=())
        for doc_id, score in ordered
    ]


def _dedupe(hits: Sequence[FusedHit], by_id: dict[int, Candidate]) -> list[FusedHit]:
    """同一 content_hash 只保留融合分最高的一条，来源合并。"""
    best: dict[str, FusedHit] = {}
    sources: dict[str, set[str]] = {}

    for hit in hits:
        candidate = by_id.get(hit.id)
        if candidate is None:
            continue
        key = candidate.content_hash
        sources.setdefault(key, set()).add(candidate.source)
        kept = best.get(key)
        if kept is None or hit.score > kept.score:
            best[key] = hit

    merged = [
        FusedHit(
            id=hit.id,
            score=hit.score,
            channels=hit.channels,
            sources=tuple(sorted(sources[by_id[hit.id].content_hash])),
        )
        for hit in best.values()
    ]
    merged.sort(key=lambda item: (-item.score, item.id))
    return merged
