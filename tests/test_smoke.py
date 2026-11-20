"""冒烟测试：守住「服务能起」与「跨通道去重规范」两件事。

用例门槛分级见 AGENTS.md「提交前检查」：现阶段为 smoke；
6 条兜底规则（追问 ≤3 层 / 主问题上限 / evaluation_failed / 会话内不重题 /
题库耗尽收尾 / excluded 不召回）随 interview-engine 落地逐条补齐。
"""

from __future__ import annotations

import hashlib

from fastapi.testclient import TestClient

from pressme.api.main import app
from scripts.seed_samples import content_hash


def test_health_returns_ok() -> None:
    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


def test_content_hash_follows_spec_concatenation() -> None:
    """所有导入通道与 seed 脚本共用同一拼接规范，否则跨通道去重失效。"""
    title, body = "JVM 内存结构", "说一下运行时数据区的划分。"
    expected = hashlib.sha256(f"{title}\n{body}".encode()).hexdigest()
    assert content_hash(title, body) == expected
    assert content_hash(title, body + " ") != expected


def test_root_never_returns_404() -> None:
    """回归守卫：`/` 要么给 SPA，要么给构建提示页，不允许 404。"""
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]


def test_api_not_shadowed_by_static_mount() -> None:
    """静态挂载到 `/` 后，`/api/*` 仍须优先匹配（问答换成 JSON 说明不是静态资源）。"""
    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")


def test_missing_asset_stays_404() -> None:
    """深链回落只针对页面路径：缺失的 JS/CSS 必须 404，不能返回 HTML。"""
    client = TestClient(app)
    resp = client.get("/assets/definitely-missing.js")
    assert resp.status_code == 404
