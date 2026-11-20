"""题库 HTTP 契约：导入、统计、排除、检索与错误语义。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from pressme.api.main import app

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
JVM = str(FIXTURES / "jvm.md")


def test_import_then_stats_and_questions(temp_db: None) -> None:
    client = TestClient(app)

    imported = client.post("/api/bank/import", json={"channel": "file", "target": JVM})
    assert imported.status_code == 200
    assert imported.json()["added"] == 3

    stats = client.get("/api/bank/stats").json()
    assert stats["total"] == 3
    assert stats["by_topic"] == [{"topic": "JVM", "count": 3}]

    questions = client.get("/api/questions").json()
    assert len(questions) == 3
    assert questions[0]["tags"]
    assert questions[0]["embedded"] is False


def test_exclude_by_source_hides_from_search_then_patch_restores(temp_db: None) -> None:
    client = TestClient(app)
    client.post("/api/bank/import", json={"channel": "file", "target": JVM})

    affected = client.post("/api/bank/exclude", json={"source": "local:jvm"}).json()
    assert affected["affected"] == 3
    assert client.get("/api/search", params={"q": "JVM"}).json()["hits"] == []

    target = next(q for q in client.get("/api/questions").json() if "JVM" in q["title"])
    patched = client.patch(f"/api/questions/{target['id']}", json={"excluded": False})
    assert patched.status_code == 200
    assert patched.json()["excluded"] is False
    assert len(client.get("/api/search", params={"q": "JVM"}).json()["hits"]) == 1


def test_search_reports_degraded_channel(temp_db: None) -> None:
    client = TestClient(app)
    client.post("/api/bank/import", json={"channel": "file", "target": JVM})

    payload = client.get("/api/search", params={"q": "索引 下推"}).json()
    assert payload["degraded"] is True
    assert payload["notes"]


def test_import_url_is_explicitly_unimplemented(temp_db: None) -> None:
    client = TestClient(app)
    resp = client.post("/api/bank/import", json={"channel": "url", "target": "https://example.com"})

    assert resp.status_code == 501
    assert "待实现" in resp.json()["detail"]


def test_import_missing_file_is_400_with_reason(temp_db: None) -> None:
    client = TestClient(app)
    resp = client.post("/api/bank/import", json={"channel": "file", "target": "nope.md"})

    assert resp.status_code == 400
    assert "路径不存在" in resp.json()["detail"]


def test_exclude_without_selector_is_400(temp_db: None) -> None:
    client = TestClient(app)
    assert client.post("/api/bank/exclude", json={}).status_code == 400


def test_exclude_batch_restore_via_excluded_false(temp_db: None) -> None:
    """批量恢复整篇文档：excluded=false 走同一端点（规格「批量恢复整篇文档」场景）。"""
    client = TestClient(app)
    client.post("/api/bank/import", json={"channel": "file", "target": JVM})
    client.post("/api/bank/exclude", json={"source": "local:jvm"})
    assert client.get("/api/bank/stats").json()["excluded"] == 3

    restored = client.post("/api/bank/exclude", json={"source": "local:jvm", "excluded": False})
    assert restored.json()["affected"] == 3
    assert client.get("/api/bank/stats").json()["excluded"] == 0
    assert client.get("/api/search", params={"q": "JVM"}).json()["hits"]


def test_import_auto_embed_is_skipped_not_rejected(temp_db: None) -> None:
    """自动嵌入未实现不应连累导入：整批照常入库，响应如实标注 skipped。"""
    client = TestClient(app)
    resp = client.post(
        "/api/bank/import", json={"channel": "file", "target": JVM, "auto_embed": True}
    )

    assert resp.status_code == 200
    assert resp.json()["added"] == 3
    assert resp.json()["auto_embed"] == "skipped"
    assert client.get("/api/bank/stats").json()["total"] == 3


def test_patch_unknown_question_is_404(temp_db: None) -> None:
    client = TestClient(app)
    assert client.patch("/api/questions/9999", json={"excluded": True}).status_code == 404
