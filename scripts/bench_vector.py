"""向量检索规模自测：造 N 条合成向量，比较 HNSW 索引与全表扫描的延迟。

用途：验证「1 万题以上需要 pgvector」这条判断，而不是靠印象。数据只写进
`source = 'local:bench'` 的合成行，跑完可用 `--clean` 删掉。

用法：
    python scripts/bench_vector.py            # 默认 10000 条
    python scripts/bench_vector.py --rows 20000
    python scripts/bench_vector.py --clean
"""

from __future__ import annotations

import argparse
import statistics
import time

from sqlalchemy import text

from pressme.bank.retrieve.pgvector import to_literal
from pressme.core.config import settings
from pressme.core.db import engine

DIM = 1024
BENCH_SOURCE = "local:bench"


def _insert(rows: int) -> None:
    with engine.begin() as connection:
        existing = connection.execute(
            text("SELECT COUNT(*) FROM questions WHERE source = :s"), {"s": BENCH_SOURCE}
        ).scalar()
        if existing and existing >= rows:
            print(f"已有 {existing} 条合成数据，跳过插入")
            return

        start = time.perf_counter()
        connection.execute(
            text(
                """
                INSERT INTO questions
                    (title, body, topic, difficulty, source, tags, content_hash,
                     excluded, created_at, updated_at, embedding)
                SELECT
                    'bench-' || i,
                    'bench body ' || i,
                    'JVM',
                    'medium',
                    :source,
                    '',
                    'bench-' || i,
                    false, now(), now(),
                    (
                        SELECT ('[' || string_agg((random() * 2 - 1)::numeric(6,4)::text, ',')
                                || ']')::vector
                        FROM generate_series(1, :dim)
                    )
                FROM generate_series(1, :rows) AS i
                """
            ),
            {"source": BENCH_SOURCE, "rows": rows, "dim": DIM},
        )
        print(f"插入 {rows} 条（{DIM} 维）：{time.perf_counter() - start:.1f}s")

    with engine.begin() as connection:
        connection.exec_driver_sql("ANALYZE questions")


def _time_query(query_vector: str, *, disable_index: bool, runs: int = 5) -> list[float]:
    samples: list[float] = []
    sql = (
        "SELECT id FROM questions "
        "WHERE excluded = false "
        "ORDER BY embedding <=> CAST(:vec AS vector) "
        "LIMIT 50"
    )
    with engine.connect() as connection:
        if disable_index:
            connection.exec_driver_sql("SET enable_indexscan = off")
            connection.exec_driver_sql("SET enable_bitmapscan = off")
        for _ in range(runs):
            start = time.perf_counter()
            connection.execute(text(sql), {"vec": query_vector}).all()
            samples.append((time.perf_counter() - start) * 1000)
    return samples


def _clean() -> None:
    with engine.begin() as connection:
        removed = connection.execute(
            text("DELETE FROM questions WHERE source = :s"), {"s": BENCH_SOURCE}
        ).rowcount
    print(f"已删除 {removed} 条合成数据")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=10_000)
    parser.add_argument("--clean", action="store_true")
    args = parser.parse_args()

    if args.clean:
        _clean()
        return 0

    print(f"目标库：{settings.db_url.rsplit('@', 1)[-1]}")
    _insert(args.rows)

    query_vector = to_literal([0.01] * DIM)
    indexed = _time_query(query_vector, disable_index=False)
    scanned = _time_query(query_vector, disable_index=True)

    def report(name: str, samples: list[float]) -> None:
        print(
            f"{name}: 中位 {statistics.median(samples):8.1f}ms"
            f"  最大 {max(samples):8.1f}ms  （{len(samples)} 次）"
        )

    report("HNSW 索引  ", indexed)
    report("顺序全扫    ", scanned)
    with engine.connect() as connection:
        total = connection.execute(text("SELECT COUNT(*) FROM questions")).scalar()
    print(f"表内总行数：{total}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
