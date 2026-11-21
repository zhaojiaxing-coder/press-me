"""检索侧的查询嵌入复用：同串命中缓存、按 provider/模型/维度隔离、失败不缓存。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from pressme import embedding
from pressme.bank import service as bank
from pressme.bank.models import EMBEDDING_DIM, Question
from pressme.core.db import session_scope
from pressme.embedding.base import EmbeddingError

JVM = Path(__file__).parents[1] / "fixtures" / "jvm.md"
UNIT = [1.0] + [0.0] * (EMBEDDING_DIM - 1)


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
