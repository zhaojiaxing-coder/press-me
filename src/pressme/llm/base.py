"""LLM 统一抽象。

契约见 openspec/specs/llm-provider/spec.md：
- 所有模型调用经 LLMProvider 协议，引擎层禁止 import 具体供应商 SDK；
- 错误统一映射为 LLMError 层级并带 retryable 标记；
- 新增供应商 = 新实现文件 + PROVIDERS 注册表登记，引擎零修改。
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol, cast


class LLMError(Exception):
    """provider 错误的统一基类。

    `retryable` 由子类给默认值，也可按实例覆盖（如 5xx 属于可重试的泛化错误）。
    引擎只重试 `retryable=True` 的错误，其余直接上抛为轮次失败。
    """

    retryable: bool = False

    def __init__(self, message: str, *, retryable: bool | None = None) -> None:
        super().__init__(message)
        if retryable is not None:
            self.retryable = retryable


class LLMTimeoutError(LLMError):
    retryable = True


class LLMRateLimitError(LLMError):
    retryable = True


class LLMAuthError(LLMError):
    retryable = False


@dataclass(frozen=True)
class ChatResponse:
    content: str
    raw: dict[str, Any] = field(default_factory=dict)


class LLMProvider(Protocol):
    """模型供应商协议。实现方见 llm/dashscope.py、llm/ollama.py、llm/mock.py。"""

    name: str

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool = False,
        temperature: float = 0.7,
    ) -> ChatResponse:
        """单轮对话。json_mode=True 时要求返回可解析 JSON。"""
        ...

    def stream_chat(self, messages: list[dict[str, str]]) -> Iterator[str]:
        """流式对话，逐段 yield 文本。"""
        ...


LLMFactory = Callable[[], "LLMProvider"]

PROVIDERS: dict[str, LLMFactory] = {}


def register_provider(name: str) -> Callable[[type], type]:
    """provider 注册装饰器：@register_provider("dashscope")。

    登记的是「类」而非实例：`get_provider()` 负责缓存实例，
    注册表本身无状态，测试可直接 monkeypatch。
    """

    def wrapper(cls: type) -> type:
        PROVIDERS[name] = cast(LLMFactory, cls)
        return cls

    return wrapper
