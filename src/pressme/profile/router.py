"""画像 HTTP 端点（契约见 resume-profile 规格「HTTP 接口」）。

只做协议转换与错误映射；解析、持久化与校正编排在 service.py。
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response

from pressme.profile import service
from pressme.profile.models import Profile
from pressme.profile.parser import NoTextLayerError, ProfileImportError
from pressme.profile.schemas import (
    ProfileImportRequest,
    ProfilePatch,
    ProfileViewModel,
)

router = APIRouter(prefix="/api/profiles", tags=["profiles"])


def _to_view(profile: Profile) -> ProfileViewModel:
    return ProfileViewModel(
        id=profile.id,
        skills=service.skills_of(profile),
        projects=service.projects_of(profile),
        education=service.education_of(profile),
        manually_edited=profile.manually_edited,
        created_at=profile.created_at,
    )


@router.post("", response_model=ProfileViewModel)
def import_profile(payload: ProfileImportRequest) -> ProfileViewModel:
    try:
        profile = service.import_pdf(payload.path)
    except NoTextLayerError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (ProfileImportError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _to_view(profile)


@router.get("/current", response_model=ProfileViewModel)
def current_profile() -> ProfileViewModel | Response:
    profile = service.current()
    if profile is None:
        return Response(status_code=204)
    return _to_view(profile)


@router.get("/{profile_id}", response_model=ProfileViewModel)
def get_profile(profile_id: int) -> ProfileViewModel:
    profile = service.get(profile_id)
    if profile is None:
        raise HTTPException(status_code=404, detail=f"画像 {profile_id} 不存在")
    return _to_view(profile)


@router.patch("/{profile_id}", response_model=ProfileViewModel)
def patch_profile(profile_id: int, payload: ProfilePatch) -> ProfileViewModel:
    fields = payload.model_fields_set
    if not fields:
        raise HTTPException(status_code=400, detail="至少提供 skills、projects、education 之一")
    profile = service.update(
        profile_id,
        skills=payload.skills if "skills" in fields else None,
        projects=payload.projects if "projects" in fields else None,
        education=payload.education if "education" in fields else None,
    )
    if profile is None:
        raise HTTPException(status_code=404, detail=f"画像 {profile_id} 不存在")
    return _to_view(profile)
