"""嵌入抽象：协议契约、确定性 mock、维度与顺序校验、失败语义、服务层落库。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from pressme import embedding
from pressme.bank import service as bank
from pressme.bank.models import EMBEDDING_DIM, Question
from pressme.core.config import settings
from pressme.core.db import session_scope
from pressme.embedding.base import DimensionMismatchError, EmbeddingError, embed_with_retry
from pressme.embedding.mock import MockEmbeddingProvider

JVM = Path(__file__).resolve().parents[1] / "fixtures" / "jvm.md"


class _FlakyProvider:
    """前 N 次抛错误（可重试或不可重试），用于验证重试与逐条降级。"""

    name = "flaky"
    dimension = 4

    def __init__(self, failures: int, *, retryable: bool = True) -> None:
        self.failures = failures
        self.retryable = retryable
        self.calls = 0

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        if self.failures > 0:
            self.failures -= 1
            raise EmbeddingError(f"fake 失败 #{self.calls}", retryable=self.retryable)
        return [[float(len(text))] * self.dimension for text in texts]


class _WrongCountProvider(_FlakyProvider):
    """条数不符：2 段文本只回 1 个向量。"""

    name = "wrong-count"

    def __init__(self) -> None:
        super().__init__(failures=0)

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [[0.0] * self.dimension]


class _WrongDimProvider(_FlakyProvider):
    """维度不符：声明 4 维，实际回 5 维。"""

    name = "wrong-dim"

    def __init__(self) -> None:
        super().__init__(failures=0)

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [[0.0] * (self.dimension + 1) for _ in texts]


class _PerItemFailureProvider(MockEmbeddingProvider):
    """整批必失败；逐条时只对含指定片段的文本失败。"""

    name = "per-item-failure"

    def __init__(self, bad: str) -> None:
        super().__init__()
        self.bad = bad

    def embed(self, texts: list[str]) -> list[list[float]]:
        if len(texts) > 1:
            raise EmbeddingError("整批失败", retryable=False)
        if self.bad in texts[0]:
            raise EmbeddingError("该条失败", retryable=False)
        return super().embed(texts)


# ---------- 协议与 mock ----------


def test_mock_is_deterministic_and_text_bound() -> None:
    provider = MockEmbeddingProvider(dimension=8)

    first = provider.embed(["索引下推"])[0]
    second = provider.embed(["索引下推"])[0]
    other = provider.embed(["事务隔离级别"])[0]

    assert first == second
    assert first != other
    assert len(first) == 8
    assert abs(sum(value * value for value in first) - 1.0) < 1e-9


def test_batch_order_matches_input() -> None:
    provider = MockEmbeddingProvider(dimension=16)
    texts = ["a", "b", "c"]

    batch = provider.embed(texts)

    assert len(batch) == len(texts)
    for index, text in enumerate(texts):
        assert batch[index] == provider.embed([text])[0]


def test_registry_resolves_by_name_and_rejects_unknown() -> None:
    provider = embedding.get_provider("mock")
    assert isinstance(provider, MockEmbeddingProvider)
    assert embedding.get_provider("mock") is provider  # 同进程复用实例

    with pytest.raises(EmbeddingError, match="未知嵌入供应商"):
        embedding.get_provider("no-such-provider")


# ---------- 失败语义 ----------


def test_retryable_error_is_retried_then_succeeds() -> None:
    provider = _FlakyProvider(failures=2, retryable=True)

    result = embed_with_retry(provider, ["a", "b"])

    assert result.error is None
    assert [vector is not None for vector in result.vectors] == [True, True]
    assert provider.calls == 3  # 第 3 次成功


def test_non_retryable_error_degrades_per_item() -> None:
    provider = _FlakyProvider(failures=99, retryable=False)

    result = embed_with_retry(provider, ["a", "b", "c"])

    assert all(vector is None for vector in result.vectors)
    assert result.failed_count == 3
    assert result.error is not None
    assert "fake 失败" in str(result.error)
    # 整批 1 次 + 逐条 3 次：不可重试错误不空转重试
    assert provider.calls == 4


def test_retry_exhausted_falls_back_to_per_item() -> None:
    # 3 次失败 = 首轮 1 + 重试 2，恰好耗尽整批预算，随后逐条调用成功
    provider = _FlakyProvider(failures=3, retryable=True)

    result = embed_with_retry(provider, ["a", "b"])

    assert result.error is not None
    assert [vector is not None for vector in result.vectors] == [True, True]


def test_non_retryable_batch_error_raises_when_per_item_disabled() -> None:
    provider = _FlakyProvider(failures=99, retryable=False)

    with pytest.raises(EmbeddingError):
        embed_with_retry(provider, ["a"], per_item=False)


def test_count_mismatch_is_rejected() -> None:
    with pytest.raises(EmbeddingError, match="顺序契约"):
        embed_with_retry(_WrongCountProvider(), ["a", "b"], per_item=False)


def test_declared_dimension_mismatch_is_rejected() -> None:
    """维度不符必须报错，禁止静默截断或填充（规格「维度一致性」）。"""
    with pytest.raises(DimensionMismatchError, match="不一致"):
        embed_with_retry(_WrongDimProvider(), ["a"], per_item=False)


def test_resolve_provider_reports_two_paths_on_dimension_mismatch(monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setitem(embedding.EMBEDDERS, "mock-768", lambda: MockEmbeddingProvider(768))
    monkeypatch.setattr(settings, "embedding_provider", "mock-768")
    embedding.reset_providers()

    with pytest.raises(DimensionMismatchError) as excinfo:
        bank.resolve_provider()

    message = str(excinfo.value)
    assert "768" in message
    assert "换用" in message
    assert "迁移列宽" in message


# ---------- 服务层：落库、维度保护、逐条失败 ----------


def test_embed_pending_fills_embeddings(temp_db: None, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(settings, "embedding_provider", "mock")
    embedding.reset_providers()

    bank.import_path(JVM, auto_embed=False)
    outcome = bank.embed_pending()

    assert outcome.total == 3
    assert outcome.embedded == 3
    assert outcome.failed == ()
    assert bank.stats().embedded == 3
    with session_scope() as session:
        assert all(row.embedded_at is not None for row in session.query(Question))


def test_embed_pending_keeps_existing_vectors_when_dimension_wrong(
    temp_db: None, monkeypatch
) -> None:  # noqa: ANN001
    """维度不符时不得破坏已有向量：入口报错，库里数据不动。"""
    unit = [1.0] + [0.0] * (EMBEDDING_DIM - 1)
    bank.import_path(JVM, auto_embed=False)
    with session_scope() as session:
        for question in session.query(Question):
            question.embedding = unit
            question.embedded_at = datetime.now()

    monkeypatch.setitem(embedding.EMBEDDERS, "mock-768", lambda: MockEmbeddingProvider(768))
    monkeypatch.setattr(settings, "embedding_provider", "mock-768")
    embedding.reset_providers()

    with pytest.raises(DimensionMismatchError):
        bank.embed_pending(all=True)

    assert bank.stats().embedded == 3


def test_embed_pending_records_per_item_failure(temp_db: None) -> None:
    """单条失败不阻塞整批：失败条目进 failed[]，其余照常落库。"""
    bank.import_path(JVM, auto_embed=False)

    with session_scope() as session:
        first = session.query(Question).order_by(Question.id).first()
        assert first is not None
        bad_text = bank._embed_text(first)
        question_id = first.id
        title = first.title

    provider = _PerItemFailureProvider(bad=bad_text)
    outcome = bank.embed_pending(provider=provider)

    assert outcome.total == 3
    assert outcome.embedded == 2
    assert len(outcome.failed) == 1
    assert outcome.failed[0].where == f"#{question_id} {title}"
    assert "该条失败" in outcome.failed[0].reason


def test_embed_pending_skips_already_embedded_unless_all(temp_db: None, monkeypatch) -> None:  # noqa: ANN001
    """增量嵌入只处理空向量；all=True 才全量重嵌。"""
    monkeypatch.setattr(settings, "embedding_provider", "mock")
    embedding.reset_providers()

    bank.import_path(JVM, auto_embed=True)
    assert bank.embed_pending(all=False).total == 0
    assert bank.embed_pending(all=True).total == 3
