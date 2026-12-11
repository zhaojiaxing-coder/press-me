"""默认策略：不重题、题库耗尽返回 None。"""

from __future__ import annotations

from pressme.bank.models import Question
from pressme.core.db import session_scope
from pressme.core.hashing import content_hash
from pressme.engine.models import Session
from pressme.engine.strategies import build_strategy


def _seed() -> int:
    with session_scope() as db:
        title = "唯一题目"
        body = "说明该问题的边界。"
        question = Question(
            title=title,
            body=body,
            answer="参考答案",
            topic="专题",
            difficulty="medium",
            source="test",
            tags="tag",
            content_hash=content_hash(title, body),
        )
        db.add(question)
        db.flush()
        return question.id


def test_strategy_skips_asked_and_returns_none_when_exhausted(temp_db: None) -> None:
    question_id = _seed()
    strategy = build_strategy("skill_first")
    session = Session(interview_type="technical", strategy="skill_first")

    first = strategy.next_question(session, set())
    assert first is not None
    assert first.id == question_id
    assert strategy.next_question(session, {question_id}) is None


def test_unknown_strategy_raises() -> None:
    try:
        build_strategy("missing")
    except ValueError as exc:
        assert "未知出题策略" in str(exc)
    else:  # pragma: no cover - 防御性断言
        raise AssertionError("未知策略必须报错")
