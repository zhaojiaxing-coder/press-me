"""报告域模型：InterviewScore（契约见 report 规格）。"""

from __future__ import annotations

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from pressme.core.db import Base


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
    # 完整 ReportView 快照：重新读取时不必重算或重调模型
    report_json: Mapped[str] = mapped_column(Text, default="")