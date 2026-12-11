"""报告 HTTP 端点（契约见 report 规格「HTTP 接口」）。

只做协议转换与错误映射；聚合、渲染与持久化在 service.py。
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import JSONResponse

from pressme.engine import service as engine_service
from pressme.report import service
from pressme.report.schemas import ReportSummary, ReportView

router = APIRouter(prefix="/api", tags=["reports"])


@router.get("/sessions/{session_id}/report", response_model=None)
def get_report(session_id: int, response: Response) -> ReportView | JSONResponse:
    session = engine_service.get_session_for_report(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"会话 {session_id} 不存在")
    if session.state not in ("finished", "reported"):
        raise HTTPException(status_code=404, detail="报告未生成")
    if service.is_generating(session_id):
        response.status_code = 202
        return JSONResponse({"state": "generating"}, status_code=202)

    view = service.ensure_report(session_id)
    if view is None:
        if service.is_generating(session_id):
            response.status_code = 202
            return JSONResponse({"state": "generating"}, status_code=202)
        raise HTTPException(status_code=404, detail="报告未生成")
    return view


@router.get("/reports", response_model=list[ReportSummary])
def list_reports() -> list[ReportSummary]:
    return service.list_reports()


@router.post("/sessions/{session_id}/report/regen", response_model=ReportView)
def regenerate_report(session_id: int) -> ReportView:
    session = engine_service.get_session_for_report(session_id)
    if session is None:
        raise HTTPException(status_code=404, detail=f"会话 {session_id} 不存在")
    if session.state not in ("finished", "reported"):
        raise HTTPException(status_code=404, detail="报告未生成")
    view = service.ensure_report(session_id, force=True)
    if view is None:
        raise HTTPException(status_code=409, detail="报告正在生成，请稍后重试")
    return view
