"""面试域公开入口：HTTP 与报告只经此处，不碰 session.py 内部。

`get_session_for_report` 是给 report 的窄视图读接口：
跨域只走 service 公开函数。
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

from pressme.core.config import settings
from pressme.engine import rubric as engine_rubric
from pressme.engine import session as engine_session
from pressme.engine.models import Session, SessionState
from pressme.engine.rubric import Rubric
from pressme.engine.schemas import SessionSummary, SessionView
from pressme.engine.session import SessionClosed, SessionNotFound
from pressme.llm import LLMProvider


def load_rubric() -> Rubric:
    """报告域经此读取评分口径，不直接 import engine.rubric。"""
    return engine_rubric.load()


def create_session(
    *,
    interview_type: str = "technical",
    strategy: str = "skill_first",
    profile_id: int | None = None,
) -> SessionView:
    row = engine_session.create_session(
        interview_type=interview_type, strategy=strategy, profile_id=profile_id
    )
    return SessionView.model_validate(engine_session.to_view_parts(row))


def get_session_view(session_id: int) -> SessionView | None:
    row = engine_session.get_session(session_id)
    if row is None:
        return None
    return SessionView.model_validate(engine_session.to_view_parts(row))


def get_session_for_report(session_id: int) -> Session | None:
    return engine_session.get_session(session_id)


def list_sessions() -> list[SessionSummary]:
    summaries: list[SessionSummary] = []
    now = datetime.now()
    for row in engine_session.list_sessions():
        turns = list(row.turns)
        last = max((turn.created_at for turn in turns), default=row.created_at)
        stale = (
            row.state == SessionState.QUESTIONING.value
            and now - last > timedelta(hours=settings.abandon_after_hours)
        )
        summaries.append(
            SessionSummary(
                id=row.id,
                state=row.state,
                interview_type=row.interview_type,
                created_at=row.created_at,
                main_question_count=engine_session.main_question_count(turns),
                stale=stale,
            )
        )
    return summaries


def validate_submission(session_id: int, answer: str) -> None:
    row = engine_session.get_session(session_id)
    if row is None:
        raise SessionNotFound(f"会话 {session_id} 不存在")
    if row.state != SessionState.QUESTIONING.value:
        raise SessionClosed("会话已结束，无法继续作答")
    if engine_session.current_turn(list(row.turns)) is None:
        raise SessionClosed("会话没有待作答的题目")
    engine_session.validate_answer(answer)


def iter_answer(
    session_id: int, answer: str, *, provider: LLMProvider | None = None
) -> Iterator[tuple[str, dict[str, Any]]]:
    yield from engine_session.iter_answer(session_id, answer, provider=provider)


def finish_session(session_id: int) -> SessionView:
    row = engine_session.finish_session(session_id)
    return SessionView.model_validate(engine_session.to_view_parts(row))


__all__ = [
    "Rubric",
    "SessionClosed",
    "SessionNotFound",
    "create_session",
    "finish_session",
    "get_session_for_report",
    "get_session_view",
    "iter_answer",
    "list_sessions",
    "load_rubric",
    "validate_submission",
]
