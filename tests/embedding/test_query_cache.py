"""查询嵌入缓存容器：TTL、容量、调用方隔离与可关闭。"""

from __future__ import annotations

from pressme.embedding.query_cache import QueryEmbeddingCache


def test_cache_hit_expires_and_is_bounded_by_lru() -> None:
    now = [100.0]
    cache = QueryEmbeddingCache(ttl_seconds=10, max_entries=2, clock=lambda: now[0])

    cache.put(("p", "m", 3, "a"), [1.0, 2.0])
    cached = cache.get(("p", "m", 3, "a"))
    assert cached == [1.0, 2.0]
    assert cached is not None
    cached.append(9.0)  # 调用方修改不能污染缓存
    assert cache.get(("p", "m", 3, "a")) == [1.0, 2.0]

    now[0] = 110.0
    assert cache.get(("p", "m", 3, "a")) is None  # 到期即失效

    now[0] = 111.0
    cache.put(("p", "m", 3, "a"), [1.0])
    cache.put(("p", "m", 3, "b"), [2.0])
    cache.get(("p", "m", 3, "a"))  # a 变为最近使用
    cache.put(("p", "m", 3, "c"), [3.0])

    assert cache.get(("p", "m", 3, "b")) is None  # 最久未用被淘汰
    assert cache.get(("p", "m", 3, "a")) == [1.0]
    assert len(cache) == 2


def test_cache_can_be_disabled() -> None:
    cache = QueryEmbeddingCache(ttl_seconds=0, max_entries=10)

    cache.put(("p", "m", 3, "a"), [1.0])

    assert cache.get(("p", "m", 3, "a")) is None
