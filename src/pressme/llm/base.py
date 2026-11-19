"""LLM 统一抽象。

契约见 openspec/specs/llm-provider/spec.md：
- 所有模型调用经 LLMProvider 协议，引擎层禁止 import 具体供应商 SDK；
- 错误统一映射为 LLMError 层级并带 retryable 标记；
- 新增供应商 = 新实现文件 + PROVIDERS 注册表登记，引擎零修改。
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Protocol


class LLMError(Exception):
    """provider 错误的统一基类。"""

    retryable: bool = False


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


PROVIDERS: dict[str, type] = {}


def register_provider(name: str) -> Any:
    """provider 注册装饰器：@register_provider("dashscope")。"""

    def wrapper(cls: type) -> type:
        PROVIDERS[name] = cls
        return cls

    return wrapper
