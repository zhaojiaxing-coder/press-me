"""测试公共 fixture：PostgreSQL + pgvector 测试库、录放 mock provider。

测试库与被测代码共用同一套 PG 实例，但库名后缀 `_test`，且每个用例前 TRUNCATE，
不会碰到本地真实语料。
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

import pressme.core.db as db_module
from pressme.bank import models as _bank_models  # noqa: F401  建表注册（测试侧组合根）
from pressme.core.db import Base
from pressme.engine import models as _engine_models  # noqa: F401  建表注册
from pressme.llm.base import ChatResponse
from pressme.profile import models as _profile_models  # noqa: F401  建表注册
from pressme.report import models as _report_models  # noqa: F401  建表注册

TEST_DB_URL = os.environ.get(
    "PRESSME_TEST_DB_URL",
    "postgresql+psycopg://pressme:pressme@localhost:5432/pressme_test",
)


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


@pytest.fixture(autouse=True)
def hermetic_embedding(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """默认锁死嵌入：不读 .env 的 Key、不自动嵌入、不发任何网络请求。

    规格「CI 离线全绿」：无 API Key 时全部嵌入用例经 mock 运行。需要嵌入的用例
    自己 monkeypatch 成 `mock` 并 `reset_providers()`。
    """
    from pressme import embedding
    from pressme.core.config import settings

    monkeypatch.setattr(settings, "embedding_provider", "dashscope")
    monkeypatch.setattr(settings, "dashscope_api_key", "")
    monkeypatch.setattr(settings, "auto_embed", False)
    embedding.reset_providers()
    try:
        yield
    finally:
        embedding.reset_providers()


def _ensure_database(url_str: str) -> None:
    """测试库不存在就建（连到 postgres 维护库执行 CREATE DATABASE）。"""
    url = make_url(url_str)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            exists = connection.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
            ).scalar()
            if not exists:
                connection.exec_driver_sql(f'CREATE DATABASE "{url.database}"')
    finally:
        admin.dispose()


@pytest.fixture(scope="session")
def pg_engine():  # noqa: ANN201 - 夹具返回 Engine
    try:
        _ensure_database(TEST_DB_URL)
        engine = create_engine(TEST_DB_URL, pool_pre_ping=True)
        with engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
    except Exception as exc:  # pragma: no cover - 环境缺失时给出可执行提示
        pytest.exit(
            f"测试需要 PostgreSQL + pgvector：{TEST_DB_URL}（{exc}）\n"
            "先执行 `make pg-up`（docker compose 的 pgvector 镜像），再跑 make ci。",
            returncode=2,
        )

    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)

    yield engine
    engine.dispose()


@pytest.fixture
def temp_db(pg_engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:  # noqa: ANN001
    """每个用例独立数据：清表 + 把全局引擎指向测试库。"""
    tables = ", ".join(table.name for table in reversed(Base.metadata.sorted_tables))
    with pg_engine.begin() as connection:
        connection.exec_driver_sql(f"TRUNCATE {tables} RESTART IDENTITY CASCADE")

    monkeypatch.setattr(db_module, "engine", pg_engine)
    monkeypatch.setattr(
        db_module,
        "SessionLocal",
        sessionmaker(bind=pg_engine, expire_on_commit=False),
    )
    yield


@pytest.fixture
def tmp_dist(monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """临时 dist 目录：不依赖 make web 的产物。

    用 TemporaryDirectory 而不是 pytest 的 tmp_path：后者的基目录在本机沙箱
    的 mkdir 拦截下会 EEXIST，属环境限制，与用例语义无关。
    """
    from pressme.core.config import settings

    with tempfile.TemporaryDirectory() as raw:
        dist = Path(raw)
        (dist / "index.html").write_text("<!doctype html><title>spa</title>", encoding="utf-8")
        monkeypatch.setattr(settings, "web_dir", dist)
        yield dist
