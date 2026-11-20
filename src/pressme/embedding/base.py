"""嵌入供应商抽象：协议、统一异常、注册表、批量重试。

消费方（`bank` 的导入/检索、画像语义信号）只面向本模块的协议编程，
禁止 import 任何具体供应商实现（规格「统一抽象接口」）。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


class EmbeddingError(Exception):
    """统一异常。超时、限流、认证失败都映射到这里，由 `retryable` 区分是否重试。"""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class DimensionMismatchError(EmbeddingError):
    """产出维度与 pgvector 列宽不一致。

    MUST NOT 静默截断或填充（规格「维度一致性」）：宁可整批失败并提示两条处理路径。
    """


@runtime_checkable
class EmbeddingProvider(Protocol):
    """供应商协议。`embed` 返回顺序 MUST 与输入一致。"""

    name: str
    dimension: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


EmbeddingFactory = Callable[[], EmbeddingProvider]

EMBEDDERS: dict[str, EmbeddingFactory] = {}


def register_embedder(name: str, factory: EmbeddingFactory) -> None:
    """新增供应商的唯一动作：实现文件 + 这里登记一行。检索与引擎零修改。"""
    EMBEDDERS[name] = factory


MAX_RETRIES = 2


@dataclass(frozen=True)
class EmbedBatchResult:
    """批量嵌入结果。

    `vectors[i] is None` 表示第 i 条失败；`item_errors[i]` 是该条的原因
    （逐条降级时为单条错误，否则回落为整批错误）；`error` 是整批失败的根因。
    """

    vectors: list[list[float] | None]
    error: EmbeddingError | None = None
    item_errors: list[str | None] = field(default_factory=list)

    @property
    def failed_count(self) -> int:
        return sum(1 for vector in self.vectors if vector is None)

    def reason_of(self, index: int) -> str:
        """取第 index 条的失败原因，兜底用整批错误或固定文案。"""
        if index < len(self.item_errors) and self.item_errors[index]:
            return str(self.item_errors[index])
        return str(self.error) if self.error else "嵌入失败"


def embed_with_retry(
    provider: EmbeddingProvider,
    texts: list[str],
    *,
    max_retries: int = MAX_RETRIES,
    per_item: bool = True,
) -> EmbedBatchResult:
    """批量嵌入，单条失败不阻塞整批。

    整批失败（`retryable` 到上限）后降级为逐条调用，仍失败的条目为 `None`，
    调用方据此把该题标为「仅 BM25 可召回」并记录原因。`per_item=False` 时
    直接抛错（调用方需要整批原子失败的场景）。
    """
    if not texts:
        return EmbedBatchResult(vectors=[])

    last_error: EmbeddingError | None = None
    for _ in range(max_retries + 1):
        try:
            vectors = provider.embed(texts)
        except EmbeddingError as exc:
            last_error = exc
            if not exc.retryable:
                break
            continue
        _assert_dimension(provider, vectors, expected=len(texts))
        return EmbedBatchResult(vectors=list(vectors))

    error = last_error or EmbeddingError("嵌入失败")
    if not per_item:
        raise error

    collected: list[list[float] | None] = []
    reasons: list[str | None] = []
    for text in texts:
        vector, reason = _one_or_none(provider, text)
        collected.append(vector)
        reasons.append(reason)
    return EmbedBatchResult(vectors=collected, error=error, item_errors=reasons)


def _one_or_none(provider: EmbeddingProvider, text: str) -> tuple[list[float] | None, str | None]:
    """整批失败后的逐条兜底：返回 (向量或 None, 失败原因)，仍遵守重试上限。"""
    reason: str | None = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            vectors = provider.embed([text])
        except EmbeddingError as exc:
            reason = str(exc)
            if not exc.retryable or attempt == MAX_RETRIES:
                return None, reason
            continue
        _assert_dimension(provider, vectors, expected=1)
        return vectors[0], None
    return None, reason  # pragma: no cover




def _assert_dimension(
    provider: EmbeddingProvider, vectors: list[list[float]], *, expected: int
) -> None:
    """顺序与条数一致性 + 维度声明校验，两处任一不符都直接报错。"""
    if len(vectors) != expected:
        raise EmbeddingError(
            f"{provider.name} 返回 {len(vectors)} 个向量，期望 {expected} 个（顺序契约被破坏）"
        )
    for vector in vectors:
        if len(vector) != provider.dimension:
            raise DimensionMismatchError(
                f"{provider.name} 产出 {len(vector)} 维向量，与声明的 {provider.dimension} 维不一致"
            )
