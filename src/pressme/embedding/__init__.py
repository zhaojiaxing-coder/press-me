"""嵌入能力包：按配置取当前供应商。

`get_provider()` 是唯一入口；消费方拿到的是 `EmbeddingProvider` 协议对象，
不知道背后是 DashScope、Ollama 还是 mock。
"""

from __future__ import annotations

from pressme.core.config import settings
from pressme.embedding import dashscope as _dashscope  # noqa: F401  注册实现
from pressme.embedding import mock as _mock  # noqa: F401
from pressme.embedding import ollama as _ollama  # noqa: F401
from pressme.embedding.base import (
    EMBEDDERS,
    DimensionMismatchError,
    EmbedBatchResult,
    EmbeddingError,
    EmbeddingProvider,
    embed_with_retry,
)
from pressme.embedding.query_cache import QueryEmbeddingCache

_CACHE: dict[str, EmbeddingProvider] = {}
query_vectors = QueryEmbeddingCache(
    ttl_seconds=settings.query_embed_ttl_seconds,
    max_entries=settings.query_embed_cache_size,
)


def get_provider(name: str | None = None) -> EmbeddingProvider:
    """按名取供应商（缺省读 `PRESSME_EMBEDDING_PROVIDER`），同进程内复用实例。"""
    key = (name or settings.embedding_provider).strip().lower()
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    factory = EMBEDDERS.get(key)
    if factory is None:
        raise EmbeddingError(
            f"未知嵌入供应商：{key}（可选：{', '.join(sorted(EMBEDDERS))}）", retryable=False
        )
    provider = factory()
    _CACHE[key] = provider
    return provider


def reset_providers() -> None:
    """改配置后同时清供应商与查询向量，避免跨模型复用旧结果。"""
    _CACHE.clear()
    query_vectors.clear()


__all__ = [
    "EMBEDDERS",
    "DimensionMismatchError",
    "EmbedBatchResult",
    "EmbeddingError",
    "EmbeddingProvider",
    "QueryEmbeddingCache",
    "embed_with_retry",
    "get_provider",
    "query_vectors",
    "reset_providers",
]
