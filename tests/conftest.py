"""测试公共 fixture：录放 mock provider，保证 pytest 全离线。"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from pressme.llm.base import ChatResponse


class FakeLLM:
    """最小 mock：按调用次数返回预置响应，未耗尽时返回固定 JSON。"""

    name = "fake"

    def __init__(self, responses: list[str] | None = None) -> None:
        self._responses = list(responses or [])
        self.calls: list[list[dict[str, str]]] = []

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool = False,
        temperature: float = 0.7,
    ) -> ChatResponse:
        self.calls.append(messages)
        if self._responses:
            return ChatResponse(content=self._responses.pop(0))
        default = (
            '{"scores": {"correctness": 4, "depth": 3, "communication": 4, '
            '"authenticity": 4}, "decision": "next_question", "reason": "fake"}'
        )
        return ChatResponse(content=default)

    def stream_chat(self, messages: list[dict[str, str]]) -> Iterator[str]:
        yield from ("fake ", "response")


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()
