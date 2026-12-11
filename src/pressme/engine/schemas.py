"""面试 HTTP 出入参与 SSE 载荷（契约见 interview-engine 规格「HTTP 接口」）。

字段名与规格表格一一对应；前端 `frontend/src/api/types.ts` 不得另立口径。
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Decision = Literal["follow_up", "next_question", "finish"]


class SessionCreateRequest(BaseModel):
    interview_type: str = "technical"
    strategy: str = "skill_first"
    profile_id: int | None = None


class AnswerRequest(BaseModel):
    # 长度由 service 按 PRESSME_MAX_ANSWER_CHARS 校验：空/超长都返回 400（不是 422）
    answer: str


class TurnView(BaseModel):
    turn_index: int
    question_text: str
    answer_text: str | None = None
    parent_turn_id: int | None = None
    scores: dict[str, float] | None = None
    decision: Decision | None = None
    feedback: str | None = None
    evaluation_failed: bool = False
    tokens_in: int = 0
    tokens_out: int = 0
    tokens_estimated: bool = False


class SessionView(BaseModel):
    id: int
    state: str
    interview_type: str
    strategy: str
    profile_id: int | None
    turns: list[TurnView]
    current_question: str | None = None


class SessionSummary(BaseModel):
    id: int
    state: str
    interview_type: str
    created_at: datetime
    main_question_count: int
    stale: bool = False


class VerdictPayload(BaseModel):
    scores: dict[str, float]
    decision: Decision
    reason: str = ""
    feedback: str = ""


class DonePayload(BaseModel):
    turn_index: int
    verdict: VerdictPayload | None
    evaluation_failed: bool
    next: dict[str, str]


class QuestionPayload(BaseModel):
    turn_index: int
    question_text: str
    parent_turn_id: int | None = None


class ErrorPayload(BaseModel):
    code: str
    message: str
    retryable: bool
