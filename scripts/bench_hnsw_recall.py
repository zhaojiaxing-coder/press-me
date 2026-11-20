"""HNSW 召回验证：ANN（近似）与精确检索的结果重合率，以及带过滤时的召回损失。

为什么需要这个：`<=>` 走 HNSW 是**近似**检索，延迟好看不代表结果对。`ef_search`
调小则快而偏，`WHERE excluded/topic` 与 ANN 组合还会在索引取回后再过滤，进一步掉召回。
本脚本在独立的 `bench_vectors` 表上跑三组对照，把「该定多少」变成数字。

合成数据不是随机散点，而是**分簇**数据（簇中心由 `sin(c*7.13 + d*0.37)` 生成，
簇内加噪声）：真实文本嵌入本就成簇，纯随机的最近邻几乎不可区分，测出来的召回率
既不可信也无法用来定参。

用法：
    python scripts/bench_hnsw_recall.py                # 1 万条 / 100 簇 / 20 探针
    python scripts/bench_hnsw_recall.py --rows 20000 --keep
    python scripts/bench_hnsw_recall.py --clean
"""

from __future__ import annotations

import argparse
import statistics
import time

from sqlalchemy import text

from pressme.core.config import settings
from pressme.core.db import engine

DIM = 1024
TABLE = "bench_vectors"
PROBES = 20
TOP_K = 20
RARE_PERCENT = 1  # 低选择性过滤：1% 的行 topic='rare'

DDL = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    id bigserial PRIMARY KEY,
    topic text NOT NULL,
    excluded boolean NOT NULL DEFAULT false,
    embedding vector({DIM})
)
"""


def _drop() -> None:
    with engine.begin() as connection:
        connection.exec_driver_sql(f"DROP TABLE IF EXISTS {TABLE}")


def _build(rows: int, clusters: int) -> None:
    _drop()
    with engine.begin() as connection:
        connection.exec_driver_sql(DDL)
        start = time.perf_counter()
        connection.execute(
            text(
                f"""
                INSERT INTO {TABLE} (topic, excluded, embedding)
                SELECT
                    CASE WHEN doc % 100 = 0 THEN 'rare' ELSE 'common' END,
                    false,
                    (
                        SELECT ('[' || string_agg(
                            (sin(c * 7.13 + d * 0.37) + (random() - 0.5) * 0.4)
                                ::numeric(8,5)::text, ',') || ']')::vector
                        FROM generate_series(1, :dim) AS d
                    )
                FROM (
                    SELECT i AS doc, (i % :clusters) AS c
                    FROM generate_series(1, :rows) AS i
                ) AS docs
                """
            ),
            {"rows": rows, "clusters": clusters, "dim": DIM},
        )
        print(f"造数 {rows} 条 / {clusters} 簇（{DIM} 维）：{time.perf_counter() - start:.1f}s")

    start = time.perf_counter()
    with engine.begin() as connection:
        connection.exec_driver_sql(
            f"CREATE INDEX ix_bench_hnsw ON {TABLE} "
            "USING hnsw (embedding vector_cosine_ops)"
        )
        connection.exec_driver_sql(f"ANALYZE {TABLE}")
    print(f"建 HNSW 索引：{time.perf_counter() - start:.1f}s")


def _probes(rows: int) -> list[str]:
    """探针 = 均匀分布的原文档向量（取库里的文本形式，避免浮点往返失真）。"""
    step = max(1, rows // PROBES)
    ids = [1 + index * step for index in range(PROBES)]
    with engine.connect() as connection:
        rows_out = connection.execute(
            text(f"SELECT embedding::text FROM {TABLE} WHERE id = ANY(:ids) ORDER BY id"),
            {"ids": ids},
        ).all()
    return [row[0] for row in rows_out]


def _neighbors(
    vector: str,
    *,
    mode: str,
    ef_search: int | None = None,
    topic: str | None = None,
    exact: bool = False,
) -> list[int]:
    found, _ = _query(vector, mode=mode, ef_search=ef_search, topic=topic, exact=exact)
    return found


def _query(
    vector: str,
    *,
    mode: str,
    ef_search: int | None = None,
    topic: str | None = None,
    exact: bool = False,
    force_ann: bool = False,
) -> tuple[list[int], str]:
    """返回 (近邻 id, 执行计划)。计划必须核对：否则可能测的是全表扫描。

    `force_ann` 关掉 seqscan：低选择性过滤时规划器会直接顺序扫描（结果精确），
    想量「ANN + 事后过滤」到底掉多少召回，只能把它逼上索引。
    """
    sql = (
        f"SELECT id FROM {TABLE} WHERE {{filter}} "
        "ORDER BY embedding <=> CAST(:vec AS vector) LIMIT :k"
    )
    clauses = ["TRUE"]
    if topic:
        clauses.append("topic = :topic")
    statement = text(sql.format(filter=" AND ".join(clauses)))
    params: dict[str, object] = {"vec": vector, "k": TOP_K}
    if topic:
        params["topic"] = topic

    with engine.connect() as connection:
        if exact:
            connection.exec_driver_sql("SET enable_indexscan = off")
            connection.exec_driver_sql("SET enable_bitmapscan = off")
        else:
            connection.exec_driver_sql("SET hnsw.iterative_scan = " + mode)
            if ef_search is not None:
                connection.exec_driver_sql(f"SET hnsw.ef_search = {int(ef_search)}")
            if force_ann:
                connection.exec_driver_sql("SET enable_seqscan = off")
        explained = connection.execute(text("EXPLAIN " + str(statement)), params).scalars().all()
        plan = " | ".join(str(row) for row in explained)
        rows = connection.execute(statement, params).all()
    return [int(row.id) for row in rows], plan


def _recall(reference: list[int], candidate: list[int]) -> float:
    if not reference:
        return 0.0
    return len(set(reference) & set(candidate)) / len(reference)


_REFERENCE: dict[tuple[str, str | None], list[int]] = {}


def _ref(vector: str, topic: str | None) -> list[int]:
    """精确结果缓存：同一 (探针, 过滤条件) 只算一次全表扫描。"""
    key = (vector, topic)
    if key not in _REFERENCE:
        _REFERENCE[key] = _neighbors(vector, mode="off", topic=topic, exact=True)
    return _REFERENCE[key]


def _run(
    vectors: list[str],
    *,
    mode: str,
    ef_search: int | None = None,
    topic: str | None = None,
    exact: bool = False,
    force_ann: bool = False,
) -> tuple[float, float, str]:
    recalls: list[float] = []
    latencies: list[float] = []
    plan = ""
    for vector in vectors:
        start = time.perf_counter()
        found, plan = _query(
            vector,
            mode=mode,
            ef_search=ef_search,
            topic=topic,
            exact=exact,
            force_ann=force_ann,
        )
        latencies.append((time.perf_counter() - start) * 1000)
        recalls.append(_recall(_ref(vector, topic), found))
    return statistics.mean(recalls), statistics.median(latencies), plan


def _report(label: str, recalls: float, median_ms: float, plan: str) -> None:
    """把计划里最关键的一行打出来：用了索引 / 全表扫，一看就知道测的是什么。"""
    node = "?"
    for part in plan.split(" | "):
        if "Scan" in part or "Index" in part:
            node = part.strip().split("  (")[0][:52]
            break
    print(f"{label:34s} recall@{TOP_K} {recalls:7.2%}  中位 {median_ms:7.1f}ms  [{node}]")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=10_000)
    parser.add_argument("--clusters", type=int, default=100)
    parser.add_argument("--clean", action="store_true")
    parser.add_argument("--keep", action="store_true", help="跑完保留合成表，便于手工复核")
    args = parser.parse_args()

    if args.clean:
        _drop()
        print(f"已删除 {TABLE}")
        return 0

    print(f"目标库：{settings.db_url.rsplit('@', 1)[-1]}")
    _build(args.rows, args.clusters)
    vectors = _probes(args.rows)

    print(f"\n== 无过滤（top-{TOP_K}，{len(vectors)} 条探针）==")
    for label, mode, ef, exact in (
        ("ANN 默认 ef_search=40", "off", None, False),
        ("ANN ef_search=100", "off", 100, False),
        ("ANN ef_search=200", "off", 200, False),
        ("ANN + relaxed（无过滤代价）", "relaxed_order", None, False),
        ("ANN + relaxed + ef=200", "relaxed_order", 200, False),
        ("顺序扫描（精确）", "off", None, True),
    ):
        _report(label, *_run(vectors, mode=mode, ef_search=ef, exact=exact))

    print(f"\n== 带低选择性过滤（topic='rare'，约 {RARE_PERCENT}% 行）==")
    print("   「规划器默认」= 顺序扫描（结果精确，无召回损失）；「强制 ANN」= 事后过滤真实代价")
    for label, mode, ef, force in (
        ("规划器默认", "off", None, False),
        ("强制 ANN，事后过滤", "off", None, True),
        ("强制 ANN + relaxed", "relaxed_order", None, True),
        ("强制 ANN + relaxed + ef=200", "relaxed_order", 200, True),
        ("强制 ANN + strict", "strict_order", None, True),
    ):
        _report(
            label,
            *_run(vectors, mode=mode, ef_search=ef, topic="rare", force_ann=force),
        )
    _report("顺序扫描（精确基线）", *_run(vectors, mode="off", topic="rare", exact=True))

    if not args.keep:
        _drop()
        print(f"\n已清理 {TABLE}（--keep 可保留）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
