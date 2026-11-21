"""录放 mock：CI 在无 Key、无网络时也能跑通全部模型调用。

查表键 = `SHA-256(json(messages + json_mode))` 前 16 位——把 `json_mode` 纳入键，
因为同一条消息在「要 JSON」与「要自然语言」下本来就是两种响应。

两种用法：
- 回放：`MockProvider(recordings={...})` 或 `MockProvider.from_file(path)`；
  未命中走 `default`（缺省是一段合法 JSON，便于 json_mode 消费方不炸）。
- 录制：`MockProvider(inner=DashScopeProvider(), record_to=path)`；真实调用一次后
  把响应落盘，之后即可离线回放。
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from pressme.llm.base import ChatResponse, LLMError, LLMProvider, register_provider

logger = logging.getLogger(__name__)

DEFAULT_RESPONSE = '{"status": "ok"}'
# 回放流式响应时的切块大小（字符）。只为让消费方看到增量，不模拟真实 token 边界。
STREAM_CHUNK = 8


def message_key(messages: list[dict[str, str]], *, json_mode: bool) -> str:
    payload = json.dumps(
        {"messages": messages, "json_mode": json_mode}, sort_keys=True, ensure_ascii=False
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


@register_provider("mock")
class MockProvider:
    name = "mock"

    def __init__(
        self,
        recordings: dict[str, str] | None = None,
        *,
        default: str = DEFAULT_RESPONSE,
        record_to: Path | None = None,
        inner: LLMProvider | None = None,
    ) -> None:
        self._recordings: dict[str, str] = dict(recordings or {})
        self._default = default
        self._record_to = record_to
        self._inner = inner

    @classmethod
    def from_file(cls, path: Path, *, default: str = DEFAULT_RESPONSE) -> MockProvider:
        """从录制文件回放。文件缺失视为空表（不让 CI 因缺录制文件而挂）。"""
        if not path.is_file():
            return cls({}, default=default)
        return cls(json.loads(path.read_text(encoding="utf-8")), default=default)

    @property
    def recordings(self) -> dict[str, str]:
        return dict(self._recordings)

    def _flush(self) -> None:
        if self._record_to is None:
            return
        self._record_to.parent.mkdir(parents=True, exist_ok=True)
        self._record_to.write_text(
            json.dumps(self._recordings, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool = False,
        temperature: float = 0.7,
    ) -> ChatResponse:
        key = message_key(messages, json_mode=json_mode)

        if self._inner is not None:  # 录制模式
            response = self._inner.chat(
                messages, json_mode=json_mode, temperature=temperature
            )
            self._recordings[key] = response.content
            self._flush()
            return response

        content = self._recordings.get(key)
        if content is None:
            logger.warning("mock 未命中录制，使用默认响应：%s", key)
            content = self._default
        return ChatResponse(content=content, raw={"mock": True, "key": key})

    def stream_chat(self, messages: list[dict[str, str]]) -> Iterator[str]:
        if self._inner is not None:
            collected: list[str] = []
            for piece in self._inner.stream_chat(messages):
                collected.append(piece)
                yield piece
            self._recordings[message_key(messages, json_mode=False)] = "".join(collected)
            self._flush()
            return

        content = self._recordings.get(message_key(messages, json_mode=False), self._default)
        for start in range(0, len(content), STREAM_CHUNK):
            yield content[start : start + STREAM_CHUNK]

    # 便于测试断言：不暴露内部 dict 本体，避免调用方顺手改掉录制表
    def __len__(self) -> int:
        return len(self._recordings)


def as_json(content: str) -> dict[str, Any]:
    """消费方取 JSON 时的统一入口：解析失败按 LLMError 上抛，不当成空对象。"""
    try:
        parsed = json.loads(content)
    except ValueError as exc:
        raise LLMError(f"模型输出不是合法 JSON：{content[:200]}") from exc
    if not isinstance(parsed, dict):
        raise LLMError(f"模型输出不是 JSON 对象：{content[:200]}")
    return parsed
