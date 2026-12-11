"""报告 HTTP 出入参（契约见 report 规格「HTTP 接口」）。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class DimensionScore(BaseModel):
    key: str
    display: str
    mean: float
    weight: float


class TopicBlock(BaseModel):
    topic: str
    dimensions: dict[str, float] = Field(default_factory=dict)
    weak: list[str] = Field(default_factory=list)
    strong: list[str] = Field(default_factory=list)
    insufficient: list[str] = Field(default_factory=list)
    # 维度 display -> 支撑该判定的轮次编号，满足「强弱项可回溯」
    evidence: dict[str, list[int]] = Field(default_factory=dict)
    samples: int = 0


class ReportTurn(BaseModel):
    turn_index: int
    question: str
    scores: dict[str, float] | None = None
    decision: str | None = None


class Suggestion(BaseModel):
    text: str
    turn_index: int | None = None


class Coverage(BaseModel):
    asked: int
    exhausted: bool = False


class TokenUsage(BaseModel):
    input: int = 0
    output: int = 0
    estimated_turns: list[int] = Field(default_factory=list)


class ReportView(BaseModel):
    session_id: int
    generated_at: datetime
    profile_id: int | None = None
    profile_snapshot: dict[str, object] = Field(default_factory=dict)
    weights: dict[str, float] = Field(default_factory=dict)
    total: float
    dimensions: list[DimensionScore]
    topics: list[TopicBlock]
    turns: list[ReportTurn]
    comments: str = ""
    suggestions: list[Suggestion] = Field(default_factory=list)
    missing_turns: list[int] = Field(default_factory=list)
    coverage: Coverage
    tokens: TokenUsage


class ReportSummary(BaseModel):
    session_id: int
    generated_at: datetime
    total: float
    dimensions: dict[str, float] = Field(default_factory=dict)
