"""面试域模型：Session / Turn（契约见 interview-engine 规格）。

跨域外键（profiles / questions）用表名声明，不 import 对方 models——
SQLAlchemy 在 create_all 时经 Base.metadata 解析。
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from pressme.core.db import Base


class SessionState(StrEnum):
    CREATED = "created"
    QUESTIONING = "questioning"
    FINISHED = "finished"
    REPORTED = "reported"


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    profile_id: Mapped[int | None] = mapped_column(ForeignKey("profiles.id"), nullable=True)
    interview_type: Mapped[str] = mapped_column(String(50), default="technical")
    strategy: Mapped[str] = mapped_column(String(50), default="skill_first")
    state: Mapped[str] = mapped_column(String(20), default=SessionState.CREATED.value)
    # max_questions / exhausted / manual / covered：报告据此标注「题库覆盖不足」
    finished_reason: Mapped[str | None] = mapped_column(String(30), nullable=True)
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
    scores_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # 维度分数（随 rubric）
    evaluation_failed: Mapped[bool] = mapped_column(default=False)
    decision: Mapped[str | None] = mapped_column(String(20), nullable=True)
    # 上下文预算：每轮用量，供报告汇总（见 interview-engine「上下文预算与费用可见」）
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    tokens_estimated: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    session: Mapped[Session] = relationship(back_populates="turns")