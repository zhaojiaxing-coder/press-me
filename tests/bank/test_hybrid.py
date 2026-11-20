"""融合与去重：RRF 排序、content_hash 去重、向量缺席时降级。"""

from __future__ import annotations

from pressme.bank.retrieve.hybrid import RRF_K, Candidate, rank


def _candidate(id_: int, hash_: str, source: str, text: str) -> Candidate:
    return Candidate(id=id_, content_hash=hash_, source=source, text=text)


def test_bm25_only_degrades_and_keeps_ranking() -> None:
    candidates = [
        _candidate(1, "h1", "local:a", "索引下推减少回表"),
        _candidate(2, "h2", "local:a", "Redis 持久化"),
    ]
    result = rank(candidates, "索引 下推")

    assert result.degraded is True
    assert result.degraded_reason is not None
    assert [hit.id for hit in result.hits] == [1]
    assert result.hits[0].channels == ("bm25",)


def test_rrf_fuses_two_channels_and_records_channels() -> None:
    candidates = [
        _candidate(1, "h1", "local:a", "索引下推"),
        _candidate(2, "h2", "local:a", "GC Roots 可达性分析"),
    ]
    result = rank(candidates, "索引", vector_scores={2: 0.9, 1: 0.5})

    assert result.degraded is False
    by_id = {hit.id: hit for hit in result.hits}
    # 2 号在向量通道第一、BM25 未命中；1 号 BM25 第一、向量第二 → 融合后 2 号分更高或并列靠前
    assert by_id[1].channels == ("bm25", "vector")
    assert by_id[2].channels == ("vector",)
    assert result.hits[0].score >= result.hits[-1].score


def test_same_content_hash_is_deduped_and_sources_merged() -> None:
    candidates = [
        _candidate(1, "same", "local:jvm", "缓存穿透用布隆过滤器"),
        _candidate(2, "same", "feishu:doc1", "缓存穿透用布隆过滤器"),
        _candidate(3, "other", "local:jvm", "缓存雪崩加随机过期"),
    ]
    result = rank(candidates, "缓存穿透")

    assert len(result.hits) == 2
    merged = next(hit for hit in result.hits if hit.id in (1, 2))
    assert merged.id == 1  # 同分时保留 id 较小者，来源合并
    assert set(merged.sources) == {"local:jvm", "feishu:doc1"}


def test_limit_and_empty_candidates() -> None:
    candidates = [_candidate(i, f"h{i}", "local:a", "缓存 面试题") for i in range(1, 6)]
    assert len(rank(candidates, "缓存", limit=2).hits) == 2

    empty = rank([], "缓存")
    assert empty.hits == ()
    assert empty.degraded is True


def test_rrf_constant_is_documented_k() -> None:
    assert RRF_K == 60
