"""向量通道：JSON 列内的定长向量做余弦相似度。

pgvector 迁移前（architecture §6），向量以 JSON 文本存于 `questions.embedding`；
千题量级在进程内算余弦足够，且与 pgvector 的 `<=>` 同口径（余弦相似度），
迁移时只需换存储与查询实现，排序结果不变。
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Sequence

from pressme.retrieve.bm25 import Hit


def encode(vector: Sequence[float]) -> str:
    return json.dumps([round(float(value), 6) for value in vector], separators=(",", ":"))


def decode(raw: str | None) -> list[float] | None:
    if not raw:
        return None
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return None
    if not isinstance(value, list) or not value:
        return None
    try:
        return [float(item) for item in value]
    except (TypeError, ValueError):
        return None


def cosine(left: Sequence[float], right: Sequence[float]) -> float:
    """余弦相似度。维度不一致返回 0（调用方应保证同维度，此处理只为不炸整批）。"""
    if len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norm_left = math.sqrt(sum(a * a for a in left))
    norm_right = math.sqrt(sum(b * b for b in right))
    if norm_left == 0 or norm_right == 0:
        return 0.0
    return dot / (norm_left * norm_right)


def search(
    rows: Iterable[tuple[int, str | None]],
    query_vector: Sequence[float],
    *,
    limit: int = 50,
    min_score: float = 0.0,
) -> list[Hit]:
    """对已嵌入的题目算余弦，返回 top-N；未嵌入或维度不符的记录直接跳过。"""
    scored: list[Hit] = []
    for question_id, raw in rows:
        vector = decode(raw)
        if vector is None:
            continue
        score = cosine(query_vector, vector)
        if score > min_score:
            scored.append(Hit(id=question_id, score=score))

    scored.sort(key=lambda item: (-item.score, item.id))
    return scored[:limit]
