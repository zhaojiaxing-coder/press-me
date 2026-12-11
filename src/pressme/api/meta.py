"""跨域运行期口径：/api/health 与 /api/meta。

分制、权重、字数与主问题上限只允许后端下发，前端不得硬编码
（否则改配置就得重新构建）。契约见 interview-engine 规格「HTTP 接口」MetaView。
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from pressme.core.config import settings
from pressme.engine import rubric

router = APIRouter(prefix="/api")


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


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "stage": "interview-engine"}


@router.get("/meta", response_model=MetaModel)
def get_meta() -> MetaModel:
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