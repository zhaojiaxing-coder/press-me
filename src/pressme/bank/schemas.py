"""题库 HTTP 出入参（契约见 question-bank 规格「HTTP 接口」）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from pressme.bank.models import Question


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


class SearchModel(BaseModel):
    query: str
    degraded: bool
    notes: list[str]
    hits: list[HitModel]


class EmbedRequest(BaseModel):
    all: bool = False


class JobAcceptedModel(BaseModel):
    """202 受理回执：嵌入与飞书同步共用（进度看 GET /bank/jobs/{id}）。"""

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


def to_model(question: Question) -> QuestionModel:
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