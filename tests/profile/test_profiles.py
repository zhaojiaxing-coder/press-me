"""画像 HTTP 契约：导入、隐私字段、当前画像、人工校正与失败不写库。"""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from pressme.api.main import app
from pressme.core.db import session_scope
from pressme.profile import service
from pressme.profile.models import Profile

RESUME = (Path(__file__).parents[1] / "fixtures" / "resume.txt").read_text(encoding="utf-8")


@pytest.fixture
def pdf_path() -> Iterator[Path]:
    # 与 conftest 相同：避免本机沙箱对 pytest tmp_path 基目录的 mkdir 拦截
    with tempfile.TemporaryDirectory() as raw:
        path = Path(raw) / "resume.pdf"
        path.write_bytes(b"%PDF-placeholder")
        yield path


def _import(client: TestClient, path: Path) -> dict:  # type: ignore[type-arg]
    response = client.post("/api/profiles", json={"path": str(path)})
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def test_current_is_204_when_no_profile(temp_db: None) -> None:
    response = TestClient(app).get("/api/profiles/current")

    assert response.status_code == 204
    assert response.content == b""


def test_import_parse_and_keep_raw_text_out_of_http(
    temp_db: None, monkeypatch: pytest.MonkeyPatch, pdf_path: Path
) -> None:
    monkeypatch.setattr(service, "extract_pdf_text", lambda path: RESUME)
    client = TestClient(app)

    body = _import(client, pdf_path)

    assert body["id"] == 1
    assert body["skills"][:2] == ["Java", "Python"]
    assert len(body["projects"]) == 2
    assert body["education"]["school"] == "示例大学"
    assert body["manually_edited"] is False
    # 字段集合必须精确：将来新增内部字段也不能顺手带进 HTTP
    assert set(body) == {
        "id",
        "skills",
        "projects",
        "education",
        "manually_edited",
        "created_at",
    }
    assert "张三" not in response_text(body)

    current = client.get("/api/profiles/current")
    assert current.status_code == 200
    assert current.json()["id"] == body["id"]
    assert client.get(f"/api/profiles/{body['id']}").json() == body

    with session_scope() as session:
        stored = session.get(Profile, body["id"])
        assert stored is not None
        assert stored.raw_text == RESUME.strip()
        assert stored.source_path == str(pdf_path)


def test_current_is_latest_created_profile(
    temp_db: None, monkeypatch: pytest.MonkeyPatch, pdf_path: Path
) -> None:
    monkeypatch.setattr(service, "extract_pdf_text", lambda path: RESUME)
    client = TestClient(app)
    first = _import(client, pdf_path)
    second = _import(client, pdf_path)

    assert second["id"] > first["id"]
    assert client.get("/api/profiles/current").json()["id"] == second["id"]


def test_patch_replaces_only_supplied_fields_and_marks_manual(
    temp_db: None, monkeypatch: pytest.MonkeyPatch, pdf_path: Path
) -> None:
    monkeypatch.setattr(service, "extract_pdf_text", lambda path: RESUME)
    client = TestClient(app)
    imported = _import(client, pdf_path)
    projects = imported["projects"]
    projects[0]["name"] = "校园跑腿（已校正）"

    response = client.patch(f"/api/profiles/{imported['id']}", json={"projects": projects})

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == imported["id"]
    assert body["projects"][0]["name"] == "校园跑腿（已校正）"
    assert body["skills"] == imported["skills"]
    assert body["education"] == imported["education"]
    assert body["manually_edited"] is True

    with session_scope() as session:
        stored = session.get(Profile, imported["id"])
        assert stored is not None
        assert stored.raw_text == RESUME.strip()


def test_empty_or_invalid_patch_does_not_mark_manual(
    temp_db: None, monkeypatch: pytest.MonkeyPatch, pdf_path: Path
) -> None:
    monkeypatch.setattr(service, "extract_pdf_text", lambda path: RESUME)
    client = TestClient(app)
    imported = _import(client, pdf_path)

    empty = client.patch(f"/api/profiles/{imported['id']}", json={})
    invalid = client.patch(
        f"/api/profiles/{imported['id']}",
        json={"projects": [{"name": "", "tech_stack": [], "highlights": []}]},
    )
    null = client.patch(f"/api/profiles/{imported['id']}", json={"skills": None})

    assert empty.status_code == 400
    assert invalid.status_code == 422
    assert null.status_code == 422
    assert client.get(f"/api/profiles/{imported['id']}").json()["manually_edited"] is False


def test_unknown_profile_is_404(temp_db: None) -> None:
    client = TestClient(app)

    assert client.get("/api/profiles/999").status_code == 404
    assert client.patch("/api/profiles/999", json={"skills": []}).status_code == 404


def test_scanning_pdf_is_422_and_writes_nothing(temp_db: None) -> None:
    client = TestClient(app)
    with tempfile.TemporaryDirectory() as raw:
        path = Path(raw) / "scan.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=72, height=72)
        with path.open("wb") as stream:
            writer.write(stream)

        response = client.post("/api/profiles", json={"path": str(path)})

    assert response.status_code == 422
    assert response.json()["detail"] == "无法提取文本，请提供文本版简历"
    with session_scope() as session:
        assert session.query(Profile).count() == 0


def test_bad_path_suffix_and_broken_pdf_are_400(temp_db: None, pdf_path: Path) -> None:
    client = TestClient(app)

    missing = client.post("/api/profiles", json={"path": str(pdf_path) + ".missing"})
    wrong_suffix = client.post("/api/profiles", json={"path": __file__})
    broken = client.post("/api/profiles", json={"path": str(pdf_path)})

    assert missing.status_code == 400
    assert wrong_suffix.status_code == 400
    assert broken.status_code == 400
    with session_scope() as session:
        assert session.query(Profile).count() == 0


def response_text(body: dict) -> str:  # type: ignore[type-arg]
    """只检查响应结构本身；不要用原始简历文本做断言输入。"""
    import json

    return json.dumps(body, ensure_ascii=False)
