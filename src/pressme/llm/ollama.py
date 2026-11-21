"""Ollama 本地模型实现（零云端依赖的备选）。

接口与 DashScope 不同：`/api/chat` + NDJSON 流，`format: "json"` 替代
`response_format`。差异全部收敛在本文件，上层只看到 `LLMProvider`。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from typing import Any

import httpx

from pressme.core.config import settings
from pressme.llm.base import (
    ChatResponse,
    LLMError,
    LLMTimeoutError,
    register_provider,
)

TIMEOUT_SECONDS = 120.0  # 本地模型首 token 可能较慢


@register_provider("ollama")
class OllamaProvider:
    name = "ollama"

    def __init__(self, *, client_factory: Callable[[], httpx.Client] | None = None) -> None:
        self.model = settings.ollama_model
        self.base_url = settings.ollama_base_url.rstrip("/")
        self._client_factory = client_factory or self._default_client

    def _default_client(self) -> httpx.Client:
        return httpx.Client(timeout=TIMEOUT_SECONDS)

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
            "stream": stream,
            "options": {"temperature": temperature},
        }
        if json_mode:
            payload["format"] = "json"
        return payload

    def _map_error(self, response: httpx.Response) -> None:
        if response.status_code == 404:
            raise LLMError(
                f"Ollama 模型不存在：{self.model}（先 `ollama pull {self.model}`）"
            )
        if response.status_code >= 500:
            raise LLMError(f"Ollama 服务端错误（{response.status_code}）", retryable=True)
        if response.status_code != 200:
            raise LLMError(
                f"Ollama 调用失败（{response.status_code}）：{response.text[:200]}"
            )

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool = False,
        temperature: float = 0.7,
    ) -> ChatResponse:
        payload = self._payload(
            messages, json_mode=json_mode, temperature=temperature, stream=False
        )
        try:
            with self._client_factory() as client:
                response = client.post(f"{self.base_url}/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"Ollama 超时：{exc}") from exc
        except httpx.HTTPError as exc:
            # 本地服务没起来是连接错误：不自动重试，直接告诉用户先启动 ollama
            raise LLMError(f"Ollama 不可达（{self.base_url}）：{exc}") from exc

        self._map_error(response)
        try:
            body = response.json()
            content = body["message"]["content"]
        except (KeyError, ValueError) as exc:
            raise LLMError(f"Ollama 响应结构异常：{response.text[:200]}") from exc
        return ChatResponse(content=str(content), raw=body)

    def stream_chat(self, messages: list[dict[str, str]]) -> Iterator[str]:
        payload = self._payload(messages, json_mode=False, temperature=0.7, stream=True)
        try:
            with self._client_factory() as client, client.stream(
                "POST", f"{self.base_url}/api/chat", json=payload
            ) as response:
                self._map_error(response)
                for line in response.iter_lines():
                    if not line.strip():
                        continue
                    try:
                        chunk = json.loads(line)
                    except ValueError:
                        continue
                    text = (chunk.get("message") or {}).get("content") or ""
                    if text:
                        yield str(text)
                    if chunk.get("done"):
                        break
        except httpx.TimeoutException as exc:
            raise LLMTimeoutError(f"Ollama 流式超时：{exc}") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama 流式不可达（{self.base_url}）：{exc}") from exc
