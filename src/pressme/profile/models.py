"""画像域模型：Profile（契约见 resume-profile 规格 Domain Model）。

已知差异：skills / projects / education 存为 JSON 串（见 architecture §6）。
raw_text 只留本地库，MUST NOT 出现在任何 HTTP 响应中（隐私红线）。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from pressme.core.db import Base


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