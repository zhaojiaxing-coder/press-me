"""画像 HTTP 出入参与结构化字段（契约见 resume-profile 规格「HTTP 接口」）。

raw_text / source_path MUST NOT 出现在任何响应模型中。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class Education(BaseModel):
    """教育经历。未识别出的字段为空串，不猜测学校或学历。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    school: str = ""
    major: str = ""
    degree: str = ""
    graduation: str = ""


class Project(BaseModel):
    """项目经历。name 必填，其余字段允许由人工后续补全。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    tech_stack: list[str] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)


class ProfileImportRequest(BaseModel):
    path: str = Field(min_length=1)


class ProfilePatch(BaseModel):
    """缺省值仅用于区分字段是否出现；显式 null 会被 Pydantic 拒绝。"""

    skills: list[str] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    education: Education = Field(default_factory=Education)


class ProfileViewModel(BaseModel):
    id: int
    skills: list[str]
    projects: list[Project]
    education: Education
    manually_edited: bool
    created_at: datetime
