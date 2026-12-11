"""面试 HTTP 契约：会话 CRUD、SSE 事件顺序与报告 404/200。"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pressme.api.main import app
from pressme.bank.models import Question
from pressme.core.config import settings
from pressme.core.db import session_scope
from pressme.core.hashing import content_hash


def _seed(count: int = 3) -> None:
    with session_scope() as db:
        for index in range(count):
            title = f"题目 {index}"
            body = f"请说明主题 {index} 的边界与取舍。"
            db.add(
                Question(
                    title=title,
                    body=body,
                    answer="参考答案",
                    topic=f"专题 {index}",
                    difficulty="medium",
                    source="test",
                    tags=f"tag{index}",
                    content_hash=content_hash(title, body),
                )
            )


def _verdict(decision: str = "next_question", follow_up: str | None = None) -> str:
    data: dict[str, object] = {
        "scores": {"correctness": 4, "depth": 3, "communication": 4, "authenticity": 4},
        "decision": decision,
        "reason": "回答结构完整",
        "feedback": "回答准确，但还可以补充边界条件与取舍。",
    }
    if follow_up:
        data["follow_up_question"] = follow_up
    return json.dumps(data, ensure_ascii=False)


def test_session_crud_and_list(temp_db: None) -> None:
    _seed()
    client = TestClient(app)

    created = client.post("/api/sessions", json={})
    assert created.status_code == 200, created.text
    body = created.json()
    assert body["state"] == "questioning"
    assert len(body["turns"]) == 1
    assert body["current_question"]

    fetched = client.get(f"/api/sessions/{body['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == body["id"]

    listed = client.get("/api/sessions")
    assert listed.status_code == 200
    assert listed.json()[0]["main_question_count"] == 1

    assert client.get("/api/sessions/999").status_code == 404


def test_answer_streams_feedback_done_question(
    temp_db: None, fake_llm, monkeypatch: pytest.MonkeyPatch  # noqa: ANN001
) -> None:
    _seed()
    monkeypatch.setattr("pressme.engine.grader.get_provider", lambda *args, **kwargs: fake_llm)
    fake_llm._responses = [_verdict("follow_up", "再具体说说边界条件？")]
    client = TestClient(app)
    session_id = client.post("/api/sessions", json={}).json()["id"]

    response = client.post(f"/api/sessions/{session_id}/answer", json={"answer": "我的回答"})

    assert response.status_code == 200
    text = response.text
    assert text.index("event: feedback") < text.index("event: done") < text.index("event: question")


def test_finish_then_report_is_available(
    temp_db: None, fake_llm, monkeypatch: pytest.MonkeyPatch  # noqa: ANN001
) -> None:
    _seed()
    monkeypatch.setattr("pressme.report.service.get_provider", lambda *args, **kwargs: fake_llm)
    fake_llm._responses = [
        json.dumps({"comments": "本场表现稳定。", "suggestions": []}, ensure_ascii=False)
    ]

    with tempfile.TemporaryDirectory() as raw:
        monkeypatch.setattr(settings, "report_dir", Path(raw))
        client = TestClient(app)
        session_id = client.post("/api/sessions", json={}).json()["id"]

        assert client.get(f"/api/sessions/{session_id}/report").status_code == 404

        finished = client.post(f"/api/sessions/{session_id}/finish")
        assert finished.status_code == 200
        assert finished.json() == {"state": "finished"}

        report = client.get(f"/api/sessions/{session_id}/report")
        assert report.status_code == 200, report.text
        assert report.json()["comments"] == "本场表现稳定。"
        assert report.json()["coverage"]["asked"] == 0

        closed = client.post(f"/api/sessions/{session_id}/answer", json={"answer": "x"})
        assert closed.status_code == 409


def test_answer_validation_and_unknown_session(temp_db: None) -> None:
    _seed()
    client = TestClient(app)
    session_id = client.post("/api/sessions", json={}).json()["id"]

    assert (
        client.post(f"/api/sessions/{session_id}/answer", json={"answer": "   "}).status_code
        == 400
    )
    assert (
        client.post("/api/sessions/999/answer", json={"answer": "回答"}).status_code == 404
    )


def test_unknown_interview_type_returns_400(temp_db: None) -> None:
    _seed()

    response = TestClient(app).post("/api/sessions", json={"interview_type": "unknown"})

    assert response.status_code == 400
