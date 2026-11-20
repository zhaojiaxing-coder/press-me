"""向量通道：PostgreSQL + pgvector 的 `<=>` 余弦距离检索。

不在进程内做全表余弦：`ORDER BY embedding <=> :q` 可走 HNSW/IVFFlat 索引，
1 万题以上仍是毫秒级。`<=>` 返回余弦距离，相似度 = 1 - 距离。

**带过滤时必须开 iterative scan**（实测，见 `scripts/bench_hnsw_recall.py`）：
HNSW 是先取近似候选再过滤，`WHERE topic = ?` 这种低选择性条件会让候选被滤空 —
1 万条 / 1% 选择性下，事后过滤的 recall@20 是 **0%**，`relaxed_order` 下回到 100%
（2.3ms → 6.8ms）。无过滤时该设置不减损召回（100%、2.0ms），故一律开启。
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.orm import Session

ITERATIVE_GUC = "hnsw.iterative_scan"
_iterative_supported: bool | None = None


def to_literal(vector: Sequence[float]) -> str:
    """pgvector 的文本输入格式：[0.1,0.2,...]。"""
    return "[" + ",".join(f"{float(value):.6f}" for value in vector) + "]"


def _supports_iterative_scan(session: Session) -> bool:
    """pgvector ≥ 0.8.0 才有这个 GUC；低版本按默认事后过滤走，不能因 SET 失败让检索崩。"""
    global _iterative_supported
    if _iterative_supported is None:
        found = session.execute(
            text("SELECT 1 FROM pg_settings WHERE name = :name"), {"name": ITERATIVE_GUC}
        ).scalar()
        _iterative_supported = bool(found)
    return _iterative_supported


def _prepare(session: Session) -> None:
    if _supports_iterative_scan(session):
        session.execute(text(f"SET {ITERATIVE_GUC} = relaxed_order"))


def score(
    session: Session,
    query_vector: Sequence[float],
    *,
    limit: int = 50,
    topic: str | None = None,
    include_excluded: bool = False,
) -> dict[int, float]:
    """返回 {question_id: 余弦相似度}，已按相似度降序截断到 limit。"""
    _prepare(session)

    clauses = ["embedding IS NOT NULL"]
    params: dict[str, object] = {"vec": to_literal(query_vector), "limit": limit}

    if not include_excluded:
        clauses.append("excluded = false")
    if topic:
        clauses.append("topic = :topic")
        params["topic"] = topic

    rows = session.execute(
        text(
            "SELECT id, 1 - (embedding <=> CAST(:vec AS vector)) AS score "
            "FROM questions "
            f"WHERE {' AND '.join(clauses)} "
            "ORDER BY embedding <=> CAST(:vec AS vector) "
            "LIMIT :limit"
        ),
        params,
    ).all()

    return {int(row.id): float(row.score) for row in rows}
