"""画像服务：PDF 导入、当前画像查询与人工原地校正。"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

from pressme.core.db import session_scope
from pressme.profile.models import Profile
from pressme.profile.parser import extract_pdf_text, parse_resume
from pressme.profile.schemas import Education, Project


def import_pdf(target: str | Path) -> Profile:
    """解析并新增画像。任何解析失败都发生在开库写入之前。"""
    path = Path(target).expanduser()
    if path.suffix.lower() != ".pdf":
        raise ValueError("仅支持 .pdf 简历")
    if not path.is_file():
        raise ValueError(f"简历文件不存在或不可读：{path}")

    parsed = parse_resume(extract_pdf_text(path))
    with session_scope() as session:
        profile = Profile(
            raw_text=parsed.raw_text,
            skills=_dumps(parsed.skills),
            projects=_dumps([item.model_dump() for item in parsed.projects]),
            education=_dumps(parsed.education.model_dump()),
            source_path=str(path),
            manually_edited=False,
        )
        session.add(profile)
        session.flush()
        session.refresh(profile)
        return profile


def current() -> Profile | None:
    with session_scope() as session:
        return session.query(Profile).order_by(Profile.id.desc()).first()


def get(profile_id: int) -> Profile | None:
    with session_scope() as session:
        return session.get(Profile, profile_id)


def update(
    profile_id: int,
    *,
    skills: Sequence[str] | None = None,
    projects: Sequence[Project] | None = None,
    education: Education | None = None,
) -> Profile | None:
    """只覆盖请求中显式给出的字段；原文与来源路径保持不变。"""
    with session_scope() as session:
        profile = session.get(Profile, profile_id)
        if profile is None:
            return None
        if skills is not None:
            profile.skills = _dumps(list(skills))
        if projects is not None:
            profile.projects = _dumps([item.model_dump() for item in projects])
        if education is not None:
            profile.education = _dumps(education.model_dump())
        profile.manually_edited = True
        session.flush()
        session.refresh(profile)
        return profile


def skills_of(profile: Profile) -> list[str]:
    value = json.loads(profile.skills or "[]")
    assert isinstance(value, list)
    return [str(item) for item in value]


def projects_of(profile: Profile) -> list[Project]:
    value = json.loads(profile.projects or "[]")
    assert isinstance(value, list)
    return [Project.model_validate(item) for item in value]


def education_of(profile: Profile) -> Education:
    return Education.model_validate(json.loads(profile.education or "{}"))


def _dumps(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
