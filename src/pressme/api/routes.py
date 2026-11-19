"""API 路由骨架。

SSE 契约（question / feedback / done）见 openspec/specs/interview-engine/spec.md。
当前为占位：路由已定义，返回明确的「未实现」响应，不谎报功能。
"""

from __future__ import annotations

from fastapi import APIRouter, FastAPI
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/api")


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "stage": "spec"}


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


@router.get("/sessions/{session_id}/report")
def get_report(session_id: int) -> JSONResponse:
    return JSONResponse(
        status_code=501,
        content={"detail": f"会话 {session_id} 报告待实现（规格：report）"},
    )


def create_app() -> FastAPI:
    app = FastAPI(title="press-me", version="0.1.0")
    app.include_router(router)
    return app
