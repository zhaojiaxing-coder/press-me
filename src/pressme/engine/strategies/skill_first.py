"""默认策略：先项目深挖、后技能八股，按画像匹配度排序。

契约见 interview-engine「出题策略可插拔」：本文件只实现选题规则，
状态机与硬规则（追问深度、主问题上限）在 session.py，不在此处。
"""

from __future__ import annotations

import logging

from pressme.bank import service as bank
from pressme.bank.models import Question
from pressme.engine.models import Session, Turn
from pressme.engine.strategies.base import register_strategy
from pressme.profile import service as profile_service

logger = logging.getLogger(__name__)


@register_strategy("skill_first")
class SkillFirstStrategy:
    name = "skill_first"

    def next_question(self, session: Session, asked_ids: set[int]) -> Question | None:
        query = self._profile_query(session)
        if query:
            try:
                for hit in bank.search(query, limit=20).hits:
                    if hit.question.id not in asked_ids:
                        return hit.question
            except Exception as exc:  # 检索失败不应中断面试，退化为题库遍历
                logger.warning("画像检索失败，退化为题库遍历：%s", exc)

        for question in bank.list_questions(limit=200, include_excluded=False):
            if question.id not in asked_ids:
                return question
        return None

    def follow_up(self, session: Session, turn: Turn, verdict: dict[str, object]) -> str | None:
        if verdict.get("decision") != "follow_up":
            return None
        text = str(verdict.get("follow_up_question") or "").strip()
        return text or None

    def closing_question(self, session: Session) -> str:
        return (
            "今天的面试到这里，感谢你的时间。"
            "请稍等，我会整理一份评估报告。"
        )

    def _profile_query(self, session: Session) -> str:
        if session.profile_id is None:
            return ""
        profile = profile_service.get(session.profile_id)
        if profile is None:
            return ""
        parts: list[str] = []
        for project in profile_service.projects_of(profile):
            if project.name:
                parts.append(project.name)
            parts.extend(project.tech_stack)
        parts.extend(profile_service.skills_of(profile))
        return " ".join(dict.fromkeys(part for part in parts if part))
