"""题库域模型（schema 契约见 question-bank 规格 Domain Model）。

存储为 PostgreSQL + pgvector，`embedding` 是原生 vector(1024) 列。
已知差异：`tags` 仍存为逗号分隔串（迁 ARRAY 属后续优化）。
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pgvector.sqlalchemy import Vector
from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from pressme.core.db import Base

# pgvector 列宽的唯一来源：EmbeddingProvider 声明的维度必须等于它，
# 不一致时按 embedding-provider 规格报错，禁止静默截断或填充。
EMBEDDING_DIM = 1024


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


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
    # 区分「因源文档消失被同步器归档」与「用户手动排除」：
    # 文档回归时只撤销前者，人工排除不被顺手改回来
    excluded_by_sync: Mapped[bool] = mapped_column(default=False)
    # 原生 pgvector 列：维度由 EmbeddingProvider 声明（默认 DashScope text-embedding-v3 = 1024）
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(EMBEDDING_DIM), nullable=True
    )
    embedded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.now, onupdate=datetime.now
    )


class SyncState(Base):
    """飞书同步增量游标：每个文档记录 token 与上次同步时间。

    `last_update_time` 存飞书侧 `modified_time`（毫秒时间戳换算成 UTC 时间），
    下次同步只对 `modified_time` 更大的文档重新拉正文——未变化的文档不消耗 API。
    `missing_at` 非空表示该文档在最近一次快照里消失，其 `source` 下题目已被置
    `excluded = true`（数据保留，文档回归时撤销）。
    """

    __tablename__ = "sync_state"
    # 同一文档可能出现在多个被同步的文件夹，游标按 (文件夹, 文档) 记
    __table_args__ = (UniqueConstraint("folder_token", "doc_token", name="uq_sync_folder_doc"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    folder_token: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    doc_token: Mapped[str] = mapped_column(String(100), nullable=False)
    doc_title: Mapped[str] = mapped_column(String(300), default="")
    # 飞书 update_time：按 UTC 毫秒存整数语义的时间，避免字符串序比较出错
    last_update_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_synced_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    missing_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)