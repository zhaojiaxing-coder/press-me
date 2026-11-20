"""冒烟测试：服务可启动、静态挂载边界、跨通道去重规范。

用例门槛分级见 AGENTS.md「提交前检查」：现阶段为 smoke；
6 条兜底规则（追问上限 / 主问题上限 / evaluation_failed / 会话内不重题 /
题库耗尽收尾 / excluded 不召回）随 interview-engine 落地逐条补齐。
"""

from __future__ import annotations

import hashlib
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pressme.api.main import app, create_app
from pressme.config import settings
from scripts.seed_samples import content_hash


@pytest.fixture
def web_client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """「前端已构建」的应用：临时 dist，不依赖 make web 的产物。

    用 TemporaryDirectory 而不是 pytest 的 tmp_path：后者的基目录在
    本机沙箱的 mkdir 拦截下会 EEXIST，属环境限制，与用例语义无关。
    """
    with tempfile.TemporaryDirectory() as raw:
        dist = Path(raw)
        (dist / "index.html").write_text("<!doctype html><title>spa</title>", encoding="utf-8")
        monkeypatch.setattr(settings, "web_dir", dist)
        yield TestClient(create_app())


def test_health_returns_ok() -> None:
    resp = TestClient(app).get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_content_hash_follows_spec_concatenation() -> None:
    """所有导入通道与 seed 脚本共用同一拼接规范，否则跨通道去重失效。"""
    title, body = "JVM 内存结构", "说一下运行时数据区的划分。"
    expected = hashlib.sha256(f"{title}\n{body}".encode()).hexdigest()
    assert content_hash(title, body) == expected
    assert content_hash(title, body + " ") != expected


def test_root_never_returns_404() -> None:
    """`/` 要么给 SPA，要么给构建提示页，不允许 404。"""
    resp = TestClient(app).get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_spa_deeplink_served_by_mount(web_client: TestClient) -> None:
    """history 路由深链必须回落 index.html，否则刷新即 404。"""
    resp = web_client.get("/report/3")
    assert resp.status_code == 200
    assert "spa" in resp.text


def test_unknown_api_path_returns_json_404(web_client: TestClient) -> None:
    """未注册 /api/* 不得被 SPA 回落吞成 200 HTML，也不得报 405。"""
    for method, path in (("GET", "/api/typo"), ("POST", "/api/sessions/1/finish")):
        resp = web_client.request(method, path)
        assert resp.status_code == 404, (method, path, resp.status_code)
        assert resp.headers["content-type"].startswith("application/json")


def test_missing_asset_stays_404(web_client: TestClient) -> None:
    """深链回落只针对页面路径：缺失的 JS/CSS 必须 404，不能返回 HTML。"""
    assert web_client.get("/assets/definitely-missing.js").status_code == 404


def test_api_not_shadowed_by_static_mount(web_client: TestClient) -> None:
    """挂载到 `/` 后，已注册的 `/api/*` 仍须优先匹配并返回 JSON。"""
    resp = web_client.get("/api/health")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
