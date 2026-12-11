"""结构化评估：解析、兜底与上下文预算。"""

from __future__ import annotations

import json

import pytest

from pressme.core.config import settings
from pressme.engine import grader, rubric
from pressme.engine.models import Session, Turn
from pressme.engine.types.base import TECHNICAL


def _verdict(
    decision: str = "next_question",
    *,
    follow_up: str | None = None,
    scores: dict[str, float] | None = None,
) -> str:
    data: dict[str, object] = {
        "scores": scores
        or {"correctness": 4, "depth": 3, "communication": 4, "authenticity": 4},
        "decision": decision,
        "reason": "回答结构完整",
        "feedback": "回答准确，但还可以补充边界条件与取舍，说明为什么这样选。",
    }
    if follow_up:
        data["follow_up_question"] = follow_up
    return json.dumps(data, ensure_ascii=False)


def _transient_session() -> tuple[Session, Turn]:
    current = Turn(turn_index=1, question_text="说说 JVM 内存结构")
    session = Session(interview_type="technical", strategy="skill_first", state="questioning")
    session.turns = [current]
    return session, current


def test_parse_accepts_fenced_json() -> None:
    raw = "```json\n" + _verdict() + "\n```"
    verdict = grader.parse_verdict(raw, rubric.load())

    assert verdict is not None
    assert verdict.scores["correctness"] == 4.0
    assert verdict.decision == "next_question"


def test_follow_up_without_question_falls_back_to_next_question() -> None:
    verdict = grader.parse_verdict(_verdict("follow_up"), rubric.load())

    assert verdict is not None
    assert verdict.decision == "next_question"
    assert "兜底" in verdict.reason


def test_out_of_range_score_is_unparseable() -> None:
    raw = _verdict(scores={"correctness": 9, "depth": 3, "communication": 4, "authenticity": 4})

    assert grader.parse_verdict(raw, rubric.load()) is None


def test_grade_retries_parse_failures(fake_llm) -> None:  # noqa: ANN001 - 夹具注入
    fake_llm._responses = ["不是 JSON", _verdict()]
    session, current = _transient_session()

    verdict = grader.grade(
        session,
        current,
        "答案",
        interview_type=TECHNICAL,
        profile_text=None,
        config=rubric.load(),
        provider=fake_llm,
    )

    assert verdict is not None
    assert verdict.decision == "next_question"
    assert len(fake_llm.calls) == 2


def test_grade_returns_none_after_three_parse_failures(fake_llm) -> None:  # noqa: ANN001
    fake_llm._responses = ["bad", "bad", "bad"]
    session, current = _transient_session()

    verdict = grader.grade(
        session,
        current,
        "答案",
        interview_type=TECHNICAL,
        profile_text=None,
        config=rubric.load(),
        provider=fake_llm,
    )

    assert verdict is None
    assert len(fake_llm.calls) == 3


def test_context_overflow_before_model_call(
    fake_llm,  # noqa: ANN001
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "max_context_tokens", 1)
    session, current = _transient_session()

    with pytest.raises(grader.ContextOverflowError):
        grader.build_messages(
            session,
            current,
            "答案",
            interview_type=TECHNICAL,
            profile_text=None,
            config=rubric.load(),
        )
    assert fake_llm.calls == []
