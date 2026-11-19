"""数据模型（SQLAlchemy 2.0 声明式）。

schema 与 openspec/specs/question-bank/spec.md 的 Domain Model 一一对应：
Question / Profile / Session / Turn / SyncState。
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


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

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)
    topic: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    difficulty: Mapped[str] = mapped_column(String(20), default="medium")
    source: Mapped[str] = mapped_column(String(300), nullable=False)
    tags: Mapped[str] = mapped_column(String(500), default="")  # 逗号分隔
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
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
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    session: Mapped[Session] = relationship(back_populates="turns")


class SyncState(Base):
    """飞书同步增量游标：每个文档记录 token 与上次同步时间。"""

    __tablename__ = "sync_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    doc_token: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    doc_title: Mapped[str] = mapped_column(String(300), default="")
    last_update_time: Mapped[str] = mapped_column(String(50), nullable=False)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class InterviewScore(Base):
    """报告用的结构化汇总（含失败轮透明性）。"""

    __tablename__ = "interview_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), nullable=False)
    correctness: Mapped[float] = mapped_column(Float)
    depth: Mapped[float] = mapped_column(Float)
    communication: Mapped[float] = mapped_column(Float)
    authenticity: Mapped[float] = mapped_column(Float)
    scored_turns: Mapped[int] = mapped_column(Integer, default=0)
    failed_turns: Mapped[int] = mapped_column(Integer, default=0)
    summary_md: Mapped[str] = mapped_column(Text, default="")
