"""面试状态机与轮次编排。

契约见 interview-engine 规格：
- 状态迁移只在本文件；具体选题规则在 strategies/，评分在 grader.py；
- 硬规则（追问层数上限、主问题上限、题库耗尽）在此兜底，优先于 LLM 决策；
- 每轮只调用一次模型（grader），本文件不发起第二次调用。
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from datetime import datetime
from typing import Any

from pressme.bank.models import Question
from pressme.core.config import settings
from pressme.core.db import session_scope
from pressme.engine import grader
from pressme.engine import rubric as rubric_module
from pressme.engine.models import Session, SessionState, Turn
from pressme.engine.strategies import build_strategy
from pressme.engine.strategies.base import Strategy
from pressme.engine.types.base import TYPES, InterviewType
from pressme.llm import LLMProvider
from pressme.profile import service as profile_service

logger = logging.getLogger(__name__)

FEEDBACK_CHUNK = 24


class SessionNotFound(Exception):
    pass


class SessionClosed(Exception):
    pass


class InvalidAnswer(ValueError):
    pass


class UnknownInterviewType(ValueError):
    pass


class UnknownStrategy(ValueError):
    pass


def question_text(question: Question) -> str:
    return f"{question.title}\n\n{question.body}"


def resolve_interview_type(key: str) -> InterviewType:
    interview_type = TYPES.get(key)
    if interview_type is None:
        raise UnknownInterviewType(
            f"未知面试类型：{key}（可选：{', '.join(sorted(TYPES))}）"
        )
    return interview_type


def resolve_strategy(name: str) -> Strategy:
    try:
        return build_strategy(name)
    except ValueError as exc:
        raise UnknownStrategy(str(exc)) from exc


def profile_text(profile_id: int | None) -> str | None:
    if profile_id is None:
        return None
    profile = profile_service.get(profile_id)
    if profile is None:
        return None
    skills = "、".join(profile_service.skills_of(profile))
    projects = profile_service.projects_of(profile)
    project_lines = [
        f"- {item.name}（{'/'.join(item.tech_stack)}）：{item.description}"
        for item in projects
    ]
    parts = [f"技能：{skills}"] if skills else []
    if project_lines:
        parts.append("项目：\n" + "\n".join(project_lines))
    return "\n".join(parts) if parts else None


def _load_turns(row: Session) -> list[Turn]:
    return list(row.turns)


def current_turn(turns: list[Turn]) -> Turn | None:
    for turn in reversed(turns):
        if turn.answer_text is None:
            return turn
    return None


def main_question_count(turns: list[Turn]) -> int:
    return sum(1 for turn in turns if turn.parent_turn_id is None)


def followup_depth(turns: list[Turn], turn: Turn) -> int:
    by_id = {item.id: item for item in turns}
    depth = 0
    cursor = turn
    while cursor.parent_turn_id is not None and cursor.parent_turn_id in by_id:
        depth += 1
        cursor = by_id[cursor.parent_turn_id]
    return depth


def _load_scores(turn: Turn) -> dict[str, float] | None:
    if not turn.scores_json:
        return None
    try:
        raw = json.loads(turn.scores_json)
    except json.JSONDecodeError:
        return None
    if not isinstance(raw, dict):
        return None
    return {str(key): float(value) for key, value in raw.items() if isinstance(value, (int, float))}


def _load_feedback(turn: Turn) -> str | None:
    if not turn.verdict_json:
        return None
    try:
        raw = json.loads(turn.verdict_json)
    except json.JSONDecodeError:
        return None
    if not isinstance(raw, dict):
        return None
    value = raw.get("feedback")
    return str(value) if value else None


def create_session(
    *,
    interview_type: str = "technical",
    strategy: str = "skill_first",
    profile_id: int | None = None,
) -> Session:
    type_def = resolve_interview_type(interview_type)
    strategy_impl = resolve_strategy(strategy)
    if profile_id is not None and profile_service.get(profile_id) is None:
        raise SessionNotFound(f"画像 {profile_id} 不存在")

    with session_scope() as db:
        row = Session(
            profile_id=profile_id,
            interview_type=type_def.key,
            strategy=strategy_impl.name,
            state=SessionState.CREATED.value,
        )
        db.add(row)
        db.flush()

        first = strategy_impl.next_question(row, set())
        if first is None:
            row.state = SessionState.FINISHED.value
            row.finished_at = datetime.now()
            row.finished_reason = "exhausted"
        else:
            row.state = SessionState.QUESTIONING.value
            db.add(
                Turn(
                    session_id=row.id,
                    turn_index=1,
                    question_id=first.id,
                    question_text=question_text(first),
                )
            )
        db.flush()
        _load_turns(row)
        return row


def get_session(session_id: int) -> Session | None:
    with session_scope() as db:
        row = db.get(Session, session_id)
        if row is None:
            return None
        _load_turns(row)
        return row


def list_sessions() -> list[Session]:
    with session_scope() as db:
        rows = db.query(Session).order_by(Session.id.desc()).all()
        for row in rows:
            _load_turns(row)
        return rows


def validate_answer(answer: str) -> str:
    text = answer.strip()
    if not text:
        raise InvalidAnswer("回答不能为空")
    if len(text) > settings.max_answer_chars:
        raise InvalidAnswer(
            f"回答超过 {settings.max_answer_chars} 字上限（当前 {len(text)} 字）"
        )
    return text


def iter_answer(
    session_id: int, answer: str, *, provider: LLMProvider | None = None
) -> Iterator[tuple[str, dict[str, Any]]]:
    """提交一轮回答，按 feedback → done → question 顺序产出事件。

    所有计算在产出前完成并落库；生成器只负责把结果分段发出。
    """
    text = validate_answer(answer)

    try:
        with session_scope() as db:
            row = db.get(Session, session_id)
            if row is None:
                raise SessionNotFound(f"会话 {session_id} 不存在")
            if row.state != SessionState.QUESTIONING.value:
                raise SessionClosed("会话已结束，无法继续作答")

            turns = _load_turns(row)
            current = current_turn(turns)
            if current is None:
                raise SessionClosed("会话没有待作答的题目")

            type_def = resolve_interview_type(row.interview_type)
            strategy_impl = resolve_strategy(row.strategy)
            config = rubric_module.load()

            try:
                verdict = grader.grade(
                    row,
                    current,
                    text,
                    interview_type=type_def,
                    profile_text=profile_text(row.profile_id),
                    config=config,
                    provider=provider,
                )
            except grader.ContextOverflowError as exc:
                yield (
                    "error",
                    {"code": "context_overflow", "message": str(exc), "retryable": False},
                )
                return

            current.answer_text = text
            if verdict is None:
                current.evaluation_failed = True
                current.decision = "next_question"
                current.verdict_json = None
                current.scores_json = None
                current.tokens_in = grader.estimate_tokens(current.question_text + text)
                current.tokens_out = 0
                current.tokens_estimated = True
                action = "next_question"
                feedback = ""
            else:
                current.verdict_json = json.dumps(
                    {
                        "scores": verdict.scores,
                        "decision": verdict.decision,
                        "reason": verdict.reason,
                        "feedback": verdict.feedback,
                        "follow_up_question": verdict.follow_up_question,
                    },
                    ensure_ascii=False,
                )
                current.scores_json = json.dumps(verdict.scores, ensure_ascii=False)
                current.decision = verdict.decision
                current.evaluation_failed = False
                current.tokens_in = verdict.tokens_in
                current.tokens_out = verdict.tokens_out
                current.tokens_estimated = verdict.tokens_estimated
                action = verdict.decision
                feedback = verdict.feedback

            next_question: Question | None = None
            next_text = ""
            parent_id: int | None = None
            depth = followup_depth(turns, current)

            if action == "follow_up":
                if depth >= settings.max_followup_depth:
                    action = "next_question"
                    logger.info(
                        "会话 %s 触发追问上限 %d，改为换题",
                        row.id,
                        settings.max_followup_depth,
                    )
                elif verdict is None or not verdict.follow_up_question:
                    action = "next_question"
                else:
                    next_text = verdict.follow_up_question
                    parent_id = current.id

            finish_reason: str | None = None
            if action == "next_question":
                if main_question_count(turns) >= settings.max_questions:
                    action = "finish"
                    finish_reason = "max_questions"
                else:
                    asked = {turn.question_id for turn in turns if turn.question_id is not None}
                    next_question = strategy_impl.next_question(row, asked)
                    if next_question is None:
                        action = "finish"
                        finish_reason = "exhausted"
                    else:
                        next_text = question_text(next_question)

            next_index: int | None = None
            if action == "finish":
                row.state = SessionState.FINISHED.value
                row.finished_at = datetime.now()
                row.finished_reason = finish_reason or row.finished_reason or "covered"
            elif action == "follow_up":
                next_index = max((turn.turn_index for turn in turns), default=0) + 1
                db.add(
                    Turn(
                        session_id=row.id,
                        turn_index=next_index,
                        question_id=None,
                        question_text=next_text,
                        parent_turn_id=parent_id,
                    )
                )
            else:
                next_index = max((turn.turn_index for turn in turns), default=0) + 1
                db.add(
                    Turn(
                        session_id=row.id,
                        turn_index=next_index,
                        question_id=next_question.id if next_question else None,
                        question_text=next_text,
                        parent_turn_id=None,
                    )
                )

            current_decision = action if action else "next_question"
            current.decision = current_decision
            db.flush()

            done_payload: dict[str, Any] = {
                "turn_index": current.turn_index,
                "verdict": (
                    None
                    if verdict is None
                    else {
                        "scores": verdict.scores,
                        "decision": verdict.decision,
                        "reason": verdict.reason,
                        "feedback": verdict.feedback,
                    }
                ),
                "evaluation_failed": verdict is None,
                "next": {"action": current_decision},
            }
            question_payload = (
                None
                if action == "finish"
                else {
                    "turn_index": next_index,
                    "question_text": next_text,
                    "parent_turn_id": parent_id,
                }
            )
    except SessionNotFound as exc:
        yield ("error", {"code": "session_not_found", "message": str(exc), "retryable": False})
        return
    except SessionClosed as exc:
        yield ("error", {"code": "session_closed", "message": str(exc), "retryable": False})
        return
    except Exception as exc:  # 未预期异常按 error 事件收束，不让 SSE 流硬断
        logger.exception("会话 %s 提交回答失败", session_id)
        yield ("error", {"code": "internal_error", "message": str(exc), "retryable": True})
        return

    for start in range(0, len(feedback), FEEDBACK_CHUNK):
        yield ("feedback", {"content": feedback[start : start + FEEDBACK_CHUNK]})
    yield ("done", done_payload)
    if question_payload is not None:
        yield ("question", question_payload)


def finish_session(session_id: int) -> Session:
    with session_scope() as db:
        row = db.get(Session, session_id)
        if row is None:
            raise SessionNotFound(f"会话 {session_id} 不存在")
        if row.state not in (SessionState.FINISHED.value, SessionState.REPORTED.value):
            row.state = SessionState.FINISHED.value
            row.finished_at = datetime.now()
            row.finished_reason = "manual"
        _load_turns(row)
        return row


def to_view_parts(row: Session) -> dict[str, Any]:
    turns = _load_turns(row)
    current = current_turn(turns)
    return {
        "id": row.id,
        "state": row.state,
        "interview_type": row.interview_type,
        "strategy": row.strategy,
        "profile_id": row.profile_id,
        "current_question": current.question_text if current else None,
        "turns": [
            {
                "turn_index": turn.turn_index,
                "question_text": turn.question_text,
                "answer_text": turn.answer_text,
                "parent_turn_id": turn.parent_turn_id,
                "scores": _load_scores(turn),
                "decision": turn.decision,
                "feedback": _load_feedback(turn),
                "evaluation_failed": turn.evaluation_failed,
                "tokens_in": turn.tokens_in,
                "tokens_out": turn.tokens_out,
                "tokens_estimated": turn.tokens_estimated,
            }
            for turn in turns
        ],
    }
