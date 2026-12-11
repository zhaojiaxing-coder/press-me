"""面试状态机：状态迁移、兜底规则与 SSE 事件顺序。"""

from __future__ import annotations

import json

import pytest

from pressme.bank.models import Question
from pressme.core.config import settings
from pressme.core.db import session_scope
from pressme.core.hashing import content_hash
from pressme.engine import service as engine_service
from pressme.engine.models import Session


def _seed(count: int) -> list[int]:
    ids: list[int] = []
    with session_scope() as db:
        for index in range(count):
            title = f"题目 {index}"
            body = f"请说明主题 {index} 的边界与取舍。"
            question = Question(
                title=title,
                body=body,
                answer="参考答案",
                topic=f"专题 {index}",
                difficulty="medium",
                source="test",
                tags=f"tag{index}",
                content_hash=content_hash(title, body),
            )
            db.add(question)
            db.flush()
            ids.append(question.id)
    return ids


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


def test_create_session_returns_first_question(temp_db: None) -> None:
    _seed(3)

    view = engine_service.create_session()

    assert view.state == "questioning"
    assert len(view.turns) == 1
    assert view.current_question == view.turns[0].question_text


def test_follow_up_creates_child_turn_and_event_order(
    temp_db: None, fake_llm  # noqa: ANN001
) -> None:
    _seed(3)
    view = engine_service.create_session()
    fake_llm._responses = [_verdict("follow_up", "再具体说说边界条件？")]

    events = list(engine_service.iter_answer(view.id, "我的回答", provider=fake_llm))

    names = [name for name, _ in events]
    assert names[0] == "feedback"
    assert names[-2:] == ["done", "question"]
    done = events[-2][1]
    assert done["next"]["action"] == "follow_up"
    assert events[-1][1]["parent_turn_id"] is not None

    updated = engine_service.get_session_view(view.id)
    assert updated is not None
    assert len(updated.turns) == 2


def test_follow_up_depth_limit_forces_new_question(
    temp_db: None, fake_llm, monkeypatch: pytest.MonkeyPatch  # noqa: ANN001
) -> None:
    monkeypatch.setattr(settings, "max_followup_depth", 1)
    _seed(3)
    view = engine_service.create_session()
    fake_llm._responses = [
        _verdict("follow_up", "追问 1"),
        _verdict("follow_up", "追问 2"),
    ]

    list(engine_service.iter_answer(view.id, "回答 1", provider=fake_llm))
    list(engine_service.iter_answer(view.id, "回答 2", provider=fake_llm))

    updated = engine_service.get_session_view(view.id)
    assert updated is not None
    # 第 2 轮是追问（深度 1），再追问会超上限，必须换题
    assert updated.turns[1].parent_turn_id is not None
    assert updated.turns[2].parent_turn_id is None


def test_max_questions_finishes_session(
    temp_db: None, fake_llm, monkeypatch: pytest.MonkeyPatch  # noqa: ANN001
) -> None:
    monkeypatch.setattr(settings, "max_questions", 1)
    _seed(2)
    view = engine_service.create_session()

    events = list(engine_service.iter_answer(view.id, "回答", provider=fake_llm))

    assert events[-1][0] == "done"
    assert events[-1][1]["next"]["action"] == "finish"
    updated = engine_service.get_session_view(view.id)
    assert updated is not None
    assert updated.state == "finished"
    assert updated.turns[0].answer_text == "回答"


def test_evaluation_failed_marks_turn_and_continues(
    temp_db: None, fake_llm  # noqa: ANN001
) -> None:
    _seed(2)
    view = engine_service.create_session()
    fake_llm._responses = ["bad", "bad", "bad"]

    events = list(engine_service.iter_answer(view.id, "回答", provider=fake_llm))

    done = events[-2][1]
    assert done["evaluation_failed"] is True
    assert done["verdict"] is None
    assert done["next"]["action"] == "next_question"
    updated = engine_service.get_session_view(view.id)
    assert updated is not None
    assert updated.state == "questioning"
    assert updated.turns[0].evaluation_failed is True


def test_question_bank_exhaustion_finishes(
    temp_db: None, fake_llm  # noqa: ANN001
) -> None:
    _seed(1)
    view = engine_service.create_session()

    events = list(engine_service.iter_answer(view.id, "回答", provider=fake_llm))

    assert events[-1][1]["next"]["action"] == "finish"
    with session_scope() as db:
        row = db.get(Session, view.id)
        assert row is not None
        assert row.finished_reason == "exhausted"


def test_session_never_repeats_question(
    temp_db: None, fake_llm  # noqa: ANN001
) -> None:
    _seed(2)
    view = engine_service.create_session()

    list(engine_service.iter_answer(view.id, "回答", provider=fake_llm))

    updated = engine_service.get_session_view(view.id)
    assert updated is not None
    assert updated.turns[0].question_text != updated.turns[1].question_text


def test_context_overflow_event_leaves_turn_unanswered(
    temp_db: None, fake_llm, monkeypatch: pytest.MonkeyPatch  # noqa: ANN001
) -> None:
    monkeypatch.setattr(settings, "max_context_tokens", 1)
    _seed(2)
    view = engine_service.create_session()

    events = list(engine_service.iter_answer(view.id, "回答", provider=fake_llm))

    assert events[0][0] == "error"
    assert events[0][1]["code"] == "context_overflow"
    updated = engine_service.get_session_view(view.id)
    assert updated is not None
    assert updated.turns[0].answer_text is None
    assert updated.state == "questioning"
