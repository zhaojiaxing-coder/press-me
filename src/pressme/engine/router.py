"""会话 HTTP 端点（契约见 interview-engine 规格「HTTP 接口」）。

当前为占位：返回明确的「未实现」响应，不谎报功能；实现随引擎落地。
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/api")


@router.post("/sessions")
def create_session() -> JSONResponse:
    return JSONResponse(
        status_code=501,
        content={"detail": "会话创建待实现（规格：interview-engine）"},
    )


@router.post("/sessions/{session_id}/answer")
def submit_answer(session_id: int) -> JSONResponse:
    return JSONResponse(
        status_code=501,
        content={"detail": f"会话 {session_id} 回答提交待实现（规格：interview-engine）"},
    )