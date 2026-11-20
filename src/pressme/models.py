"""数据模型（SQLAlchemy 2.0 声明式）。

目标 schema 对齐 openspec/specs/question-bank/spec.md 的 Domain Model
（Question / Profile / Session / Turn / SyncState）。存储为 PostgreSQL + pgvector，
`embedding` 是原生 vector(1024) 列。已知差异：`tags` 仍存为逗号分隔串、
`skills` / `projects` 存为 JSON 串（迁 ARRAY/JSONB 属后续优化）。
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# pgvector 列宽的唯一来源：EmbeddingProvider 声明的维度必须等于它，
# 不一致时按 embedding-provider 规格报错，禁止静默截断或填充。
EMBEDDING_DIM = 1024


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class SessionState(StrEnum):
    CREATED = "created"
    QUESTIONING = "questioning"
    FINISHED = "finished"
    REPORTED = "reported"


class Question(Base):
    __tablename__ = "questions"
    # 同一道题可来自多个来源（md / 飞书 / URL）各存一条，检索层按 content_hash 去重
    __table_args__ = (UniqueConstraint("content_hash", "source", name="uq_question_hash_source"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    topic: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    difficulty: Mapped[str] = mapped_column(String(20), default="medium")
    source: Mapped[str] = mapped_column(String(300), nullable=False)
    tags: Mapped[str] = mapped_column(String(500), default="")  # 逗号分隔
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # 为 true 的题不参与检索与选题（如 HR 面语料），标记可逆、不删数据
    excluded: Mapped[bool] = mapped_column(default=False, index=True)
    # 原生 pgvector 列：维度由 EmbeddingProvider 声明（默认 DashScope text-embedding-v3 = 1024）
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(EMBEDDING_DIM), nullable=True
    )
    embedded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now
    )


class Profile(Base):
    __tablename__ = "profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    raw_text: Mapped[str] = mapped_column(Text, nullable=False)
    skills: Mapped[str] = mapped_column(Text, default="")  # JSON 数组
    projects: Mapped[str] = mapped_column(Text, default="[]")  # JSON
    education: Mapped[str] = mapped_column(Text, default="{}")
    source_path: Mapped[str] = mapped_column(String(500), default="")
    manually_edited: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int | None] = mapped_column(ForeignKey("profiles.id"), nullable=True)
    interview_type: Mapped[str] = mapped_column(String(50), default="technical")
    strategy: Mapped[str] = mapped_column(String(50), default="skill_first")
    state: Mapped[str] = mapped_column(String(20), default=SessionState.CREATED.value)
    report_md_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    turns: Mapped[list[Turn]] = relationship(
        back_populates="session", order_by="Turn.turn_index", cascade="all, delete-orphan"
    )


class Turn(Base):
    __tablename__ = "turns"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), nullable=False)
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    question_id: Mapped[int | None] = mapped_column(ForeignKey("questions.id"), nullable=True)
    parent_turn_id: Mapped[int | None] = mapped_column(ForeignKey("turns.id"), nullable=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    answer_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    verdict_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # 结构化评估
    scores_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # 四维度分数
    evaluation_failed: Mapped[bool] = mapped_column(default=False)
    decision: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # 上下文预算：每轮用量，供报告汇总（见 interview-engine「上下文预算与费用可见」）
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    tokens_estimated: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    session: Mapped[Session] = relationship(back_populates="turns")


class SyncState(Base):
    """飞书同步增量游标：每个文档记录 token 与上次同步时间。"""

    __tablename__ = "sync_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    doc_token: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    doc_title: Mapped[str] = mapped_column(String(300), default="")
    # 飞书 update_time：按 UTC 毫秒存整数语义的时间，避免字符串序比较出错
    last_update_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class InterviewScore(Base):
    """报告用的结构化汇总（含失败轮透明性）。

    维度不建列：跟随 config/rubric.yaml（扩展点 #5「改配置零代码」），
    dimensions_json 形如 {"correctness": 4.1, "depth": 3.2, ...}。
    """

    __tablename__ = "interview_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), nullable=False)
    total_score: Mapped[float] = mapped_column(default=0.0)
    dimensions_json: Mapped[str] = mapped_column(Text, default="{}")
    # 生成时的维度权重快照，保证权重调整后历史分数仍可比
    weights_json: Mapped[str] = mapped_column(Text, default="{}")
    rubric_version: Mapped[str] = mapped_column(String(20), default="1")
    # 生成时的画像快照（skills / projects JSON），使画像后续编辑不污染历史对比
    profile_snapshot: Mapped[str] = mapped_column(Text, default="{}")
    scored_turns: Mapped[int] = mapped_column(Integer, default=0)
    failed_turns: Mapped[int] = mapped_column(Integer, default=0)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    summary_md: Mapped[str] = mapped_column(Text, default="")
