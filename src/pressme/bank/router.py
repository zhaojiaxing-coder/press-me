"""题库 HTTP 端点（契约见 question-bank 规格「HTTP 接口」）。

只做协议转换与错误映射，业务一律在 service.py。
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Response

from pressme.bank import jobs as job_registry
from pressme.bank import service
from pressme.bank.ingest.base import ImporterError
from pressme.bank.schemas import (
    AffectedModel,
    EmbedRequest,
    ExcludeRequest,
    FailedItemModel,
    HitModel,
    ImportRequest,
    ImportResultModel,
    JobAcceptedModel,
    JobStatusModel,
    QuestionModel,
    QuestionPatch,
    SearchModel,
    StatsModel,
    TopicCountModel,
    to_model,
)
from pressme.embedding import DimensionMismatchError, EmbeddingError

router = APIRouter(prefix="/api")


@router.post("/bank/import", response_model=None)
def import_corpus(
    payload: ImportRequest, response: Response
) -> ImportResultModel | JobAcceptedModel:
    """三通道导入。file / url 同步返回 `ImportResult`；feishu 返回 202 + job。

    规格「HTTP 接口」：长任务（飞书同步、嵌入）以 202 + job_id 返回，
    单文件与单页不得无谓引入轮询。
    """
    if payload.channel == "feishu":
        try:
            job = service.start_feishu_sync(payload.target)
        except ImporterError as exc:
            # 凭证缺失 / 权限不足 / 清单拉取失败都在 202 之前报，不进后台
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        response.status_code = 202
        return JobAcceptedModel(job_id=job.job_id, total=job.total)

    try:
        if payload.channel == "url":
            # 单页抓取：规格要求同步返回 ImportResult，不引入轮询
            report = service.import_url(payload.target, auto_embed=payload.auto_embed)
        else:
            report = service.import_path(payload.target, auto_embed=payload.auto_embed)
    except ImporterError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return _to_import_model(report)


def _to_import_model(report: service.ImportReport) -> ImportResultModel:
    return ImportResultModel(
        channel=report.channel,
        added=report.added,
        skipped=report.skipped,
        failed=[FailedItemModel(target=item.where, reason=item.reason) for item in report.failed],
        # done / skipped / not_requested：嵌入不可用不改变入库结论，如实标注
        auto_embed=report.auto_embed,
    )


@router.get("/bank/stats", response_model=StatsModel)
def bank_stats() -> StatsModel:
    data = service.stats()
    return StatsModel(
        total=data.total,
        embedded=data.embedded,
        excluded=data.excluded,
        by_topic=[TopicCountModel(topic=topic, count=count) for topic, count in data.by_topic],
    )


@router.get("/questions", response_model=list[QuestionModel])
def list_questions(
    topic: str | None = None,
    q: str | None = None,
    limit: int = Query(default=20, ge=1, le=200),
) -> list[QuestionModel]:
    return [to_model(item) for item in service.list_questions(topic=topic, q=q, limit=limit)]


@router.patch("/questions/{question_id}", response_model=QuestionModel)
def patch_question(question_id: int, payload: QuestionPatch) -> QuestionModel:
    if service.get_question(question_id) is None:
        raise HTTPException(status_code=404, detail=f"题目 {question_id} 不存在")
    service.set_excluded(ids=[question_id], excluded=payload.excluded)

    updated = service.get_question(question_id)
    if updated is None:  # pragma: no cover - 竞态下才会出现
        raise HTTPException(status_code=404, detail=f"题目 {question_id} 不存在")
    return to_model(updated)


@router.post("/bank/exclude", response_model=AffectedModel)
def exclude_questions(payload: ExcludeRequest) -> AffectedModel:
    try:
        affected = service.set_excluded(
            ids=payload.ids, source=payload.source, excluded=payload.excluded
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return AffectedModel(affected=affected)


@router.post("/bank/embed", response_model=JobAcceptedModel, status_code=202)
def embed_questions(payload: EmbedRequest) -> JobAcceptedModel:
    """异步嵌入：202 + job_id，进度经 `GET /api/bank/jobs/{job_id}` 轮询。

    维度不符、供应商不可用在这里就报 400——不能让前端拿到 202 却永远等不到结果。
    """
    try:
        job = service.start_embed_job(all=payload.all)
    except (DimensionMismatchError, EmbeddingError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JobAcceptedModel(job_id=job.job_id, total=job.total)


@router.get("/bank/jobs/{job_id}", response_model=JobStatusModel)
def get_job(job_id: str) -> JobStatusModel:
    job = job_registry.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"任务 {job_id} 不存在或已过期")
    return JobStatusModel(
        job_id=job.job_id,
        kind=job.kind,
        state=job.state,
        processed=job.processed,
        total=job.total,
        failed=[FailedItemModel(target=where, reason=reason) for where, reason in job.failed],
        message=job.message,
    )


@router.get("/search", response_model=SearchModel)
def search(
    q: str = Query(min_length=1, description="查询词"),
    topic: str | None = None,
    limit: int = Query(default=20, ge=1, le=100),
) -> SearchModel:
    outcome = service.search(q, topic=topic, limit=limit)
    return SearchModel(
        query=q,
        degraded=outcome.degraded,
        notes=list(outcome.notes),
        hits=[
            HitModel(
                question=to_model(hit.question),
                score=hit.score,
                channels=list(hit.channels),
                sources=list(hit.sources),
            )
            for hit in outcome.hits
        ],
    )