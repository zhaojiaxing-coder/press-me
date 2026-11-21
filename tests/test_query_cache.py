"""查询嵌入缓存：TTL、容量、隔离与「失败不缓存」。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from pressme import bank, embedding
from pressme.db import session_scope
from pressme.embedding.base import EmbeddingError
from pressme.embedding.query_cache import QueryEmbeddingCache
from pressme.models import EMBEDDING_DIM, Question

JVM = Path(__file__).parent / "fixtures" / "jvm.md"
UNIT = [1.0] + [0.0] * (EMBEDDING_DIM - 1)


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


class _CountingProvider:
    name = "counting"
    dimension = EMBEDDING_DIM
    model = "v1"

    def __init__(self) -> None:
        self.calls: list[str] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.extend(texts)
        return [UNIT for _ in texts]


class _FailOnceProvider(_CountingProvider):
    name = "fail-once"

    def __init__(self) -> None:
        super().__init__()
        self.failed = False

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.extend(texts)
        if not self.failed:
            self.failed = True
            raise EmbeddingError("临时失败", retryable=False)
        return [UNIT for _ in texts]


def _prepare_bank(monkeypatch) -> None:  # noqa: ANN001
    bank.import_path(JVM, auto_embed=False)
    with session_scope() as session:
        for question in session.query(Question):
            question.embedding = UNIT
            question.embedded_at = datetime.now()
    embedding.query_vectors.clear()


def _use(monkeypatch, provider: _CountingProvider) -> None:  # noqa: ANN001
    monkeypatch.setattr(bank, "resolve_provider", lambda: provider)


def test_search_reuses_vector_for_same_query_and_isolates_model(
    temp_db: None, monkeypatch
) -> None:  # noqa: ANN001
    _prepare_bank(monkeypatch)
    provider = _CountingProvider()
    _use(monkeypatch, provider)

    first = bank.search("索引下推", limit=5)
    second = bank.search("索引下推", limit=5)

    assert first.degraded is False
    assert second.degraded is False
    assert provider.calls == ["索引下推"]  # 第二次走缓存，没有再调 API

    provider.model = "v2"
    bank.search("索引下推", limit=5)
    assert provider.calls == ["索引下推", "索引下推"]  # 模型变了必须重算

    bank.search("事务隔离级别", limit=5)
    assert provider.calls[-1] == "事务隔离级别"


def test_search_does_not_cache_failures(temp_db: None, monkeypatch) -> None:  # noqa: ANN001
    _prepare_bank(monkeypatch)
    provider = _FailOnceProvider()
    _use(monkeypatch, provider)

    degraded = bank.search("索引下推", limit=5)
    recovered = bank.search("索引下推", limit=5)

    assert degraded.degraded is True
    assert recovered.degraded is False
    assert provider.calls == ["索引下推", "索引下推"]
