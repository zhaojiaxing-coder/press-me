"""面试 HTTP 端点（契约见 interview-engine 规格「HTTP 接口」）。

只做协议转换与错误映射；状态机与评估在 service/session/grader。
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from pressme.engine import service
from pressme.engine.schemas import (
    AnswerRequest,
    SessionCreateRequest,
    SessionSummary,
    SessionView,
)
from pressme.engine.session import (
    InvalidAnswer,
    SessionClosed,
    SessionNotFound,
    UnknownInterviewType,
    UnknownStrategy,
)
from pressme.report import service as report_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["sessions"])


def _sse(events: Iterator[tuple[str, dict[str, Any]]]) -> Iterator[str]:
    for index, (event, data) in enumerate(events, start=1):
        yield f"id: {index}\nevent: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _generate_report(session_id: int) -> None:
    try:
        report_service.ensure_report(session_id)
    except Exception:  # 报告失败不改变面试结论，下次 GET 会重试
        logger.exception("会话 %s 报告生成失败", session_id)


@router.post("/sessions", response_model=SessionView)
def create_session(payload: SessionCreateRequest | None = None) -> SessionView:
    request = payload or SessionCreateRequest()
    try:
        return service.create_session(
            interview_type=request.interview_type,
            strategy=request.strategy,
            profile_id=request.profile_id,
        )
    except UnknownInterviewType as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except UnknownStrategy as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/sessions", response_model=list[SessionSummary])
def list_sessions() -> list[SessionSummary]:
    return service.list_sessions()


@router.get("/sessions/{session_id}", response_model=SessionView)
def get_session(session_id: int) -> SessionView:
    view = service.get_session_view(session_id)
    if view is None:
        raise HTTPException(status_code=404, detail=f"会话 {session_id} 不存在")
    return view


@router.post("/sessions/{session_id}/answer")
def submit_answer(session_id: int, payload: AnswerRequest) -> StreamingResponse:
    try:
        service.validate_submission(session_id, payload.answer)
    except InvalidAnswer as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except SessionClosed as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    def _events() -> Iterator[str]:
        yield from _sse(service.iter_answer(session_id, payload.answer))
        view = service.get_session_view(session_id)
        if view is not None and view.state == "finished":
            _generate_report(session_id)

    return StreamingResponse(_events(), media_type="text/event-stream")


@router.post("/sessions/{session_id}/finish")
def finish_session(session_id: int) -> dict[str, str]:
    try:
        view = service.finish_session(session_id)
    except SessionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    _generate_report(session_id)
    return {"state": view.state}
