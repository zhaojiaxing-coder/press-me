"""报告 HTTP 端点（契约见 report 规格「HTTP 接口」）。

当前为占位：返回明确的「未实现」响应，不谎报功能；实现随报告能力落地。
"""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter(prefix="/api")


@router.get("/sessions/{session_id}/report")
def get_report(session_id: int) -> JSONResponse:
    return JSONResponse(
        status_code=501,
        content={"detail": f"会话 {session_id} 报告待实现（规格：report）"},
    )