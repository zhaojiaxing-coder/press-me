"""LLM 能力包：按配置取当前供应商。

`get_provider()` 是唯一入口；消费方拿到的是 `LLMProvider` 协议对象，
不知道背后是 DashScope、Ollama 还是 mock。引擎与报告层禁止 import 具体供应商。
"""

from __future__ import annotations

from pressme.core.config import settings
from pressme.llm import dashscope as _dashscope  # noqa: F401  注册实现
from pressme.llm import mock as _mock  # noqa: F401
from pressme.llm import ollama as _ollama  # noqa: F401
from pressme.llm.base import (
    PROVIDERS,
    ChatResponse,
    LLMAuthError,
    LLMError,
    LLMProvider,
    LLMRateLimitError,
    LLMTimeoutError,
)
from pressme.llm.mock import MockProvider, as_json, message_key

_CACHE: dict[str, LLMProvider] = {}

MAX_RETRIES = 2


def get_provider(name: str | None = None) -> LLMProvider:
    """按名取供应商（缺省读 `PRESSME_LLM_PROVIDER`），同进程内复用实例。"""
    key = (name or settings.llm_provider).strip().lower()
    cached = _CACHE.get(key)
    if cached is not None:
        return cached

    factory = PROVIDERS.get(key)
    if factory is None:
        raise LLMError(
            f"未知 LLM 供应商：{key}（可选：{', '.join(sorted(PROVIDERS))}）", retryable=False
        )
    provider = factory()
    _CACHE[key] = provider
    return provider


def reset_providers() -> None:
    _CACHE.clear()


def chat_with_retry(
    provider: LLMProvider,
    messages: list[dict[str, str]],
    *,
    json_mode: bool = False,
    temperature: float = 0.7,
    retries: int = MAX_RETRIES,
) -> ChatResponse:
    """仅对 `retryable=True` 的错误重试（至多 `retries` 次），其余立刻上抛。

    规格把重试挂在引擎上；本函数是引擎唯一的重试入口，避免每个消费方各写一遍
    且口径不一（比如把认证失败也重试三次）。
    """
    attempt = 0
    while True:
        try:
            return provider.chat(messages, json_mode=json_mode, temperature=temperature)
        except LLMError as exc:
            if not exc.retryable or attempt >= retries:
                raise
            attempt += 1


__all__ = [
    "MAX_RETRIES",
    "PROVIDERS",
    "ChatResponse",
    "LLMAuthError",
    "LLMError",
    "LLMProvider",
    "LLMRateLimitError",
    "LLMTimeoutError",
    "MockProvider",
    "as_json",
    "chat_with_retry",
    "get_provider",
    "message_key",
    "reset_providers",
]
