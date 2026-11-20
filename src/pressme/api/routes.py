"""API 路由。

已实现：/api/health、/api/meta、/api/bank/{import,stats,exclude,embed}、
/api/bank/jobs/{id}、/api/questions、/api/search。
未实现：会话与报告（返回 501 并指向规格），不谎报功能。
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from pressme import bank, rubric
from pressme import jobs as job_registry
from pressme.config import settings
from pressme.embedding import DimensionMismatchError, EmbeddingError
from pressme.ingest.base import ImporterError
from pressme.models import Question

router = APIRouter(prefix="/api")


# ---------- schemas ----------


class FailedItemModel(BaseModel):
    target: str
    reason: str


class ImportRequest(BaseModel):
    channel: Literal["file", "url", "feishu"]
    target: str = Field(min_length=1)
    auto_embed: bool | None = None


class ImportResultModel(BaseModel):
    channel: str
    added: int
    skipped: int
    failed: list[FailedItemModel]
    auto_embed: str = "not_requested"


class TopicCountModel(BaseModel):
    topic: str
    count: int


class StatsModel(BaseModel):
    total: int
    embedded: int
    excluded: int
    by_topic: list[TopicCountModel]


class QuestionModel(BaseModel):
    id: int
    title: str
    body: str
    answer: str | None
    topic: str
    difficulty: str
    source: str
    tags: list[str]
    excluded: bool
    embedded: bool


class QuestionPatch(BaseModel):
    excluded: bool


class ExcludeRequest(BaseModel):
    source: str | None = None
    ids: list[int] | None = None
    excluded: bool = True


class AffectedModel(BaseModel):
    affected: int


class HitModel(BaseModel):
    question: QuestionModel
    score: float
    channels: list[str]
    sources: list[str]


class DimensionMeta(BaseModel):
    key: str
    display: str
    weight: float


class RubricMeta(BaseModel):
    version: str
    scale_min: int
    scale_max: int
    weak: float
    strong: float
    min_samples: int
    dimensions: list[DimensionMeta]


class MetaModel(BaseModel):
    max_answer_chars: int
    max_questions: int
    max_followup_depth: int
    max_context_tokens: int
    rubric: RubricMeta


class SearchModel(BaseModel):
    query: str
    degraded: bool
    notes: list[str]
    hits: list[HitModel]


class EmbedRequest(BaseModel):
    all: bool = False


class EmbedAcceptedModel(BaseModel):
    job_id: str
    total: int


class JobStatusModel(BaseModel):
    job_id: str
    kind: Literal["embed", "import_feishu"]
    state: Literal["running", "done", "failed"]
    processed: int
    total: int
    failed: list[FailedItemModel]
    message: str | None = None


def _to_model(question: Question) -> QuestionModel:
    return QuestionModel(
        id=question.id,
        title=question.title,
        body=question.body,
        answer=question.answer,
        topic=question.topic,
        difficulty=question.difficulty,
        source=question.source,
        tags=[tag for tag in question.tags.split(",") if tag],
        excluded=question.excluded,
        embedded=question.embedding is not None,
    )


# ---------- 健康检查 ----------


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "stage": "question-bank"}


@router.get("/meta", response_model=MetaModel)
def get_meta() -> MetaModel:
    """前端运行期需要的口径：字数上限、主问题上限、rubric 分制与权重。

    这些值只允许后端下发，前端不得硬编码（否则改配置就得重新构建）。
    """
    try:
        config = rubric.load()
    except rubric.RubricError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return MetaModel(
        max_answer_chars=settings.max_answer_chars,
        max_questions=settings.max_questions,
        max_followup_depth=settings.max_followup_depth,
        max_context_tokens=settings.max_context_tokens,
        rubric=RubricMeta(
            version=config.version,
            scale_min=config.scale_min,
            scale_max=config.scale_max,
            weak=config.weak,
            strong=config.strong,
            min_samples=config.min_samples,
            dimensions=[
                DimensionMeta(key=item.key, display=item.display, weight=item.weight)
                for item in config.dimensions
            ],
        ),
    )


# ---------- 题库 ----------


@router.post("/bank/import", response_model=ImportResultModel)
def import_corpus(payload: ImportRequest) -> ImportResultModel:
    if payload.channel != "file":
        raise HTTPException(
            status_code=501,
            detail=(
                f"{payload.channel} 通道待实现"
                "（规格：question-bank「外部 URL 导入」/「飞书文档同步」）"
            ),
        )
    try:
        report = bank.import_path(payload.target, auto_embed=payload.auto_embed)
    except ImporterError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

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
    data = bank.stats()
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
    return [_to_model(item) for item in bank.list_questions(topic=topic, q=q, limit=limit)]


@router.patch("/questions/{question_id}", response_model=QuestionModel)
def patch_question(question_id: int, payload: QuestionPatch) -> QuestionModel:
    if bank.get_question(question_id) is None:
        raise HTTPException(status_code=404, detail=f"题目 {question_id} 不存在")
    bank.set_excluded(ids=[question_id], excluded=payload.excluded)

    updated = bank.get_question(question_id)
    if updated is None:  # pragma: no cover - 竞态下才会出现
        raise HTTPException(status_code=404, detail=f"题目 {question_id} 不存在")
    return _to_model(updated)


@router.post("/bank/exclude", response_model=AffectedModel)
def exclude_questions(payload: ExcludeRequest) -> AffectedModel:
    try:
        affected = bank.set_excluded(
            ids=payload.ids, source=payload.source, excluded=payload.excluded
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return AffectedModel(affected=affected)


@router.post("/bank/embed", response_model=EmbedAcceptedModel, status_code=202)
def embed_questions(payload: EmbedRequest) -> EmbedAcceptedModel:
    """异步嵌入：202 + job_id，进度经 `GET /api/bank/jobs/{job_id}` 轮询。

    维度不符、供应商不可用在这里就报 400——不能让前端拿到 202 却永远等不到结果。
    """
    try:
        job = bank.start_embed_job(all=payload.all)
    except (DimensionMismatchError, EmbeddingError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return EmbedAcceptedModel(job_id=job.job_id, total=job.total)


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
    outcome = bank.search(q, topic=topic, limit=limit)
    return SearchModel(
        query=q,
        degraded=outcome.degraded,
        notes=list(outcome.notes),
        hits=[
            HitModel(
                question=_to_model(hit.question),
                score=hit.score,
                channels=list(hit.channels),
                sources=list(hit.sources),
            )
            for hit in outcome.hits
        ],
    )


# ---------- 未实现能力 ----------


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
