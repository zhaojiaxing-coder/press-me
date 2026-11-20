"""嵌入 HTTP 契约：202 + 轮询、维度错误同步报、自动嵌入状态如实回传。"""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from pressme import embedding
from pressme.api.main import app
from pressme.core.config import settings
from pressme.embedding.mock import MockEmbeddingProvider

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
JVM = str(FIXTURES / "jvm.md")


def _use_mock(monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(settings, "embedding_provider", "mock")
    monkeypatch.setattr(settings, "auto_embed", False)
    embedding.reset_providers()


def _wait_job(client: TestClient, job_id: str, timeout: float = 10.0) -> dict:  # type: ignore[type-arg]
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        payload = client.get(f"/api/bank/jobs/{job_id}").json()
        if payload["state"] != "running":
            return payload
        time.sleep(0.01)
    raise AssertionError(f"任务 {job_id} 在 {timeout}s 内未完成")


def test_embed_returns_202_then_job_completes(temp_db: None, monkeypatch) -> None:  # noqa: ANN001
    _use_mock(monkeypatch)
    client = TestClient(app)
    client.post("/api/bank/import", json={"channel": "file", "target": JVM})
    assert client.get("/api/bank/stats").json()["embedded"] == 0

    accepted = client.post("/api/bank/embed", json={})
    assert accepted.status_code == 202
    body = accepted.json()
    assert body["total"] == 3
    assert body["job_id"]

    done = _wait_job(client, body["job_id"])
    assert done["state"] == "done"
    assert done["kind"] == "embed"
    assert done["processed"] == done["total"] == 3
    assert done["failed"] == []
    assert client.get("/api/bank/stats").json()["embedded"] == 3


def test_embed_all_reembeds_after_full_run(temp_db: None, monkeypatch) -> None:  # noqa: ANN001
    _use_mock(monkeypatch)
    client = TestClient(app)
    client.post("/api/bank/import", json={"channel": "file", "target": JVM})
    done = _wait_job(client, client.post("/api/bank/embed", json={}).json()["job_id"])
    assert done["state"] == "done"

    # 增量模式已无空向量：total 0，仍返回 202（任务合法但没事可做）
    incremental = client.post("/api/bank/embed", json={}).json()
    assert incremental["total"] == 0
    assert _wait_job(client, incremental["job_id"])["state"] == "done"

    full = client.post("/api/bank/embed", json={"all": True}).json()
    assert full["total"] == 3


def test_embed_dimension_mismatch_is_400_and_keeps_data(temp_db: None, monkeypatch) -> None:  # noqa: ANN001
    """维度不符必须在 202 之前报错：不能让前端拿到 job 却永远等不到结果。"""
    _use_mock(monkeypatch)
    client = TestClient(app)
    client.post("/api/bank/import", json={"channel": "file", "target": JVM})
    _wait_job(client, client.post("/api/bank/embed", json={}).json()["job_id"])

    monkeypatch.setitem(embedding.EMBEDDERS, "mock-768", lambda: MockEmbeddingProvider(768))
    monkeypatch.setattr(settings, "embedding_provider", "mock-768")
    embedding.reset_providers()

    resp = client.post("/api/bank/embed", json={"all": True})

    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert "768" in detail and "迁移列宽" in detail
    assert client.get("/api/bank/stats").json()["embedded"] == 3


def test_embed_unknown_provider_is_400(temp_db: None, monkeypatch) -> None:  # noqa: ANN001
    monkeypatch.setattr(settings, "embedding_provider", "no-such")
    embedding.reset_providers()

    resp = TestClient(app).post("/api/bank/embed", json={})

    assert resp.status_code == 400
    assert "未知嵌入供应商" in resp.json()["detail"]


def test_unknown_job_is_404(temp_db: None) -> None:
    assert TestClient(app).get("/api/bank/jobs/nope").status_code == 404


def test_embed_all_failed_marks_job_failed(temp_db: None, monkeypatch) -> None:  # noqa: ANN001
    """provider 不可用（无 Key）：任务必须落 failed，不能报 done 假装成功。"""
    monkeypatch.setattr(settings, "embedding_provider", "dashscope")
    monkeypatch.setattr(settings, "dashscope_api_key", "")
    embedding.reset_providers()
    client = TestClient(app)
    client.post("/api/bank/import", json={"channel": "file", "target": JVM})

    accepted = client.post("/api/bank/embed", json={})
    assert accepted.status_code == 202

    job = _wait_job(client, accepted.json()["job_id"])
    assert job["state"] == "failed"
    assert "全部 3 条嵌入失败" in job["message"]
    assert len(job["failed"]) == 3
    assert "DASHSCOPE_API_KEY" in job["failed"][0]["reason"]
    assert client.get("/api/bank/stats").json()["embedded"] == 0


def test_import_auto_embed_reports_done_when_provider_works(temp_db: None, monkeypatch) -> None:  # noqa: ANN001
    _use_mock(monkeypatch)
    monkeypatch.setattr(settings, "auto_embed", True)

    resp = TestClient(app).post(
        "/api/bank/import", json={"channel": "file", "target": JVM, "auto_embed": True}
    )

    assert resp.status_code == 200
    assert resp.json()["auto_embed"] == "done"
    assert resp.json()["added"] == 3
    assert TestClient(app).get("/api/bank/stats").json()["embedded"] == 3


def test_import_auto_embed_skipped_when_provider_unavailable(temp_db: None, monkeypatch) -> None:  # noqa: ANN001
    """无 Key 时不得连累导入：整批照常入库，状态标 skipped。"""
    monkeypatch.setattr(settings, "embedding_provider", "dashscope")
    monkeypatch.setattr(settings, "dashscope_api_key", "")
    embedding.reset_providers()

    resp = TestClient(app).post(
        "/api/bank/import", json={"channel": "file", "target": JVM, "auto_embed": True}
    )

    assert resp.status_code == 200
    assert resp.json()["added"] == 3
    assert resp.json()["auto_embed"] == "skipped"
    assert TestClient(app).get("/api/bank/stats").json()["total"] == 3


def test_import_auto_embed_not_requested_when_disabled(temp_db: None, monkeypatch) -> None:  # noqa: ANN001
    _use_mock(monkeypatch)

    resp = TestClient(app).post(
        "/api/bank/import", json={"channel": "file", "target": JVM, "auto_embed": False}
    )

    assert resp.json()["auto_embed"] == "not_requested"
    assert TestClient(app).get("/api/bank/stats").json()["embedded"] == 0
