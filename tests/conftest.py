"""测试公共 fixture：录放 mock provider，保证 pytest 全离线。"""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import pressme.db as db_module
from pressme.llm.base import ChatResponse
from pressme.models import Base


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


@pytest.fixture
def temp_db(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """每个用例一份独立的 SQLite 库，避免测试之间与本地 data/ 互相污染。

    用 TemporaryDirectory 而非 pytest 的 tmp_path：后者的基目录在本机沙箱的
    mkdir 拦截下会 EEXIST（环境限制，与用例语义无关）。
    """
    with tempfile.TemporaryDirectory() as raw:
        engine = create_engine(
            f"sqlite:///{Path(raw) / 'test.db'}", connect_args={"check_same_thread": False}
        )
        Base.metadata.create_all(engine)
        monkeypatch.setattr(
            db_module, "SessionLocal", sessionmaker(bind=engine, expire_on_commit=False)
        )
        try:
            yield
        finally:
            engine.dispose()
