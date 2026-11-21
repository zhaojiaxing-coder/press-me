"""DashScope（阿里云百炼）LLM 实现，走 OpenAI 兼容模式。

只在本文件 import HTTP 客户端；上层一律经 `LLMProvider` 协议调用。
`client_factory` 可注入，测试用 `httpx.MockTransport` 覆盖请求构造与错误映射。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from typing import Any

import httpx

from pressme.core.config import settings
from pressme.llm.base import (
    ChatResponse,
    LLMAuthError,
    LLMError,
    LLMRateLimitError,
    LLMTimeoutError,
    register_provider,
)

ENDPOINT = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
TIMEOUT_SECONDS = 60.0


@register_provider("dashscope")
class DashScopeProvider:
    name = "dashscope"

    def __init__(self, *, client_factory: Callable[[], httpx.Client] | None = None) -> None:
        self.model = settings.dashscope_model
        self.api_key = settings.dashscope_api_key
        self._client_factory = client_factory or self._default_client

    def _default_client(self) -> httpx.Client:
        return httpx.Client(timeout=TIMEOUT_SECONDS)

    def _headers(self) -> dict[str, str]:
        """认证头随请求走而非随 client：client 可注入/复用，key 变更必须立刻生效。"""
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _guard_key(self) -> None:
        if not self.api_key:
            raise LLMAuthError(
                "未配置 PRESSME_DASHSCOPE_API_KEY：无法调用 DashScope"
                "（可改用 PRESSME_LLM_PROVIDER=ollama 或 mock）"
            )

    def _payload(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool,
        temperature: float,
        stream: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "stream": stream,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        return payload

    def _raise_for_status(self, response: httpx.Response) -> None:
        if response.status_code == 429:
            raise LLMRateLimitError("DashScope 被限流（429）")
        if response.status_code in (401, 403):
            raise LLMAuthError(
                f"DashScope 认证失败（{response.status_code}）：检查 PRESSME_DASHSCOPE_API_KEY"
            )
        if response.status_code >= 500:
            raise LLMError(
                f"DashScope 服务端错误（{response.status_code}）", retryable=True
            )
        if response.status_code != 200:
            raise LLMError(
                f"DashScope 调用失败（{response.status_code}）：{response.text[:200]}"
            )

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool = False,
        temperature: float = 0.7,
    ) -> ChatResponse:
        self._guard_key()
        payload = self._payload(
            messages, json_mode=json_mode, temperature=temperature, stream=False
        )
        try:
            with self._client_factory() as client:
                response = client.post(ENDPOINT, json=payload, headers=self._headers())
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"DashScope 超时：{exc}") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"DashScope 网络错误：{exc}", retryable=True) from exc

        self._raise_for_status(response)
        try:
            body = response.json()
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as exc:
            raise LLMError(f"DashScope 响应结构异常：{response.text[:200]}") from exc
        return ChatResponse(content=str(content), raw=body)

    def stream_chat(self, messages: list[dict[str, str]]) -> Iterator[str]:
        self._guard_key()
        payload = self._payload(messages, json_mode=False, temperature=0.7, stream=True)
        try:
            client = self._client_factory()
            with client.stream(
                "POST", ENDPOINT, json=payload, headers=self._headers()
            ) as response:
                self._raise_for_status(response)
                for line in response.iter_lines():
                    chunk = _parse_sse(line)
                    if chunk:
                        yield chunk
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"DashScope 流式超时：{exc}") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"DashScope 流式网络错误：{exc}", retryable=True) from exc


def _parse_sse(line: str) -> str:
    """`data: {...}` → delta 文本。`[DONE]` 与空行返回空串。"""
    if not line.startswith("data:"):
        return ""
    data = line[5:].strip()
    if not data or data == "[DONE]":
        return ""
    try:
        payload = json.loads(data)
        return str(payload["choices"][0]["delta"].get("content") or "")
    except (KeyError, IndexError, ValueError, TypeError):
        return ""
