"""报告聚合、持久化与渲染。

契约见 report 规格：
- 均分只统已评估轮次，失败轮单独列出且不计入；
- 维度与阈值只从 `engine.rubric` 读取，不硬编码维度名；
- 报告以 Markdown 落盘，结构化摘要写 `interview_scores`；
- 重新生成先归档旧版到 `history/`。
"""

from __future__ import annotations

import json
import logging
import shutil
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from pressme.bank import service as bank_service
from pressme.core.config import settings
from pressme.core.db import session_scope
from pressme.engine import rubric as rubric_module
from pressme.engine import service as engine_service
from pressme.engine.models import Session, SessionState
from pressme.llm import LLMProvider, chat_with_retry, get_provider
from pressme.profile import service as profile_service
from pressme.report.models import InterviewScore
from pressme.report.renderers import RENDERERS
from pressme.report.schemas import ReportSummary, ReportView

logger = logging.getLogger(__name__)

RENDERER_NAME = "markdown"
_GENERATING: set[int] = set()
_LOCK = threading.Lock()


def report_dir() -> Path:
    return Path(settings.report_dir)


def is_generating(session_id: int) -> bool:
    with _LOCK:
        return session_id in _GENERATING


def _load_scores(turn: Any) -> dict[str, float] | None:
    if not turn.scores_json:
        return None
    try:
        raw = json.loads(turn.scores_json)
    except json.JSONDecodeError:
        return None
    if not isinstance(raw, dict):
        return None
    scores = {
        str(key): float(value)
        for key, value in raw.items()
        if isinstance(value, (int, float))
    }
    return scores or None


def _topic_of(turn: Any, turns_by_id: dict[int, Any]) -> str:
    cursor = turn
    while cursor is not None and cursor.question_id is None and cursor.parent_turn_id is not None:
        cursor = turns_by_id.get(cursor.parent_turn_id)
    if cursor is None or cursor.question_id is None:
        return "未分类"
    question = bank_service.get_question(cursor.question_id)
    return question.topic if question is not None else "未分类"


def _profile_snapshot(profile_id: int | None) -> dict[str, object]:
    if profile_id is None:
        return {}
    profile = profile_service.get(profile_id)
    if profile is None:
        return {}
    return {
        "skills": profile_service.skills_of(profile),
        "projects": [item.model_dump() for item in profile_service.projects_of(profile)],
    }


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def analyze(session: Session, config: rubric_module.Rubric) -> dict[str, Any]:
    """把会话轮次聚合成纯数据（renderer 与 HTTP 共用一份口径）。"""
    turns = list(session.turns)
    turns_by_id = {turn.id: turn for turn in turns}
    answered = [turn for turn in turns if turn.answer_text is not None]
    scored = [turn for turn in answered if not turn.evaluation_failed and _load_scores(turn)]

    dimensions: list[dict[str, Any]] = []
    for dim in config.dimensions:
        values = [
            scores[dim.key]
            for turn in scored
            if (scores := _load_scores(turn)) is not None and dim.key in scores
        ]
        dimensions.append(
            {"key": dim.key, "display": dim.display, "mean": _mean(values), "weight": dim.weight}
        )

    weight_sum = sum(dim.weight for dim in config.dimensions) or 1.0
    total = sum(float(item["mean"]) * float(item["weight"]) for item in dimensions) / weight_sum

    topics_map: dict[str, list[Any]] = {}
    for turn in scored:
        topics_map.setdefault(_topic_of(turn, turns_by_id), []).append(turn)

    topics: list[dict[str, object]] = []
    for topic, items in sorted(topics_map.items()):
        topic_dims: dict[str, float] = {}
        evidence: dict[str, list[int]] = {}
        weak: list[str] = []
        strong: list[str] = []
        insufficient: list[str] = []
        for dim in config.dimensions:
            scored_items: list[Any] = []
            dim_values: list[float] = []
            for turn in items:
                scores = _load_scores(turn)
                if scores is not None and dim.key in scores:
                    scored_items.append(turn)
                    dim_values.append(scores[dim.key])
            mean = _mean(dim_values)
            topic_dims[dim.key] = round(mean, 3)
            evidence[dim.display] = [turn.turn_index for turn in scored_items]
            if len(items) < config.min_samples:
                insufficient.append(dim.display)
            elif mean < config.weak:
                weak.append(dim.display)
            elif mean >= config.strong:
                strong.append(dim.display)
        topics.append(
            {
                "topic": topic,
                "dimensions": topic_dims,
                "weak": weak,
                "strong": strong,
                "insufficient": insufficient,
                "evidence": evidence,
                "samples": len(items),
            }
        )

    tokens_in = sum(turn.tokens_in for turn in answered)
    tokens_out = sum(turn.tokens_out for turn in answered)
    estimated_turns = [
        turn.turn_index
        for turn in answered
        if turn.tokens_estimated and (turn.tokens_in or turn.tokens_out)
    ]

    return {
        "generated_at": datetime.now(),
        "profile_id": session.profile_id,
        "profile_snapshot": _profile_snapshot(session.profile_id),
        "weights": {dim.key: dim.weight for dim in config.dimensions},
        "total": round(total, 3),
        "dimensions": dimensions,
        "topics": topics,
        "turns": [
            {
                "turn_index": turn.turn_index,
                "question": turn.question_text,
                "scores": _load_scores(turn),
                "decision": turn.decision,
            }
            for turn in answered
        ],
        "missing_turns": [
            turn.turn_index
            for turn in answered
            if turn.evaluation_failed or _load_scores(turn) is None
        ],
        "coverage": {
            "asked": sum(1 for turn in answered if turn.parent_turn_id is None),
            "exhausted": session.finished_reason == "exhausted",
        },
        "tokens": {
            "input": tokens_in,
            "output": tokens_out,
            "estimated_turns": estimated_turns,
        },
    }


def _extract_json(text: str) -> dict[str, Any] | None:
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = candidate.strip("`")
        if candidate.startswith("json"):
            candidate = candidate[4:]
        candidate = candidate.strip()
    try:
        value = json.loads(candidate)
    except json.JSONDecodeError:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            value = json.loads(candidate[start : end + 1])
        except json.JSONDecodeError:
            return None
    return value if isinstance(value, dict) else None


def _fallback_narrative(analysis: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    turns_count = len(analysis["turns"])
    total = float(analysis["total"])
    comments = f"本场共完成 {turns_count} 个回答轮次，总分 {total:.2f}。"
    suggestions: list[dict[str, Any]] = []
    display_to_key = {
        str(item["display"]): str(item["key"]) for item in analysis["dimensions"]
    }
    for topic in analysis["topics"]:
        for display in topic["weak"]:
            key = display_to_key.get(display, display)
            mean = topic["dimensions"].get(key)
            if mean is None:
                continue
            evidence = topic.get("evidence", {}).get(display, [])
            suggestions.append(
                {
                    "text": (
                        f"「{topic['topic']}」的{display}均分 {float(mean):.1f}，"
                        "建议复看该专题对应轮次。"
                    ),
                    "turn_index": evidence[0] if evidence else None,
                }
            )
    if not suggestions:
        comments += " 各维度均达到阈值，可继续加大追问深度。"
    return comments, suggestions


def _narrative(
    analysis: dict[str, Any], *, provider: LLMProvider | None = None
) -> tuple[str, list[dict[str, Any]]]:
    """一次模型调用生成综合评语与建议；失败时用确定性文案兜底。"""
    summary = {
        "total": analysis["total"],
        "dimensions": analysis["dimensions"],
        "topics": [
            {
                "topic": item["topic"],
                "weak": item["weak"],
                "strong": item["strong"],
                "samples": item["samples"],
            }
            for item in analysis["topics"]
        ],
        "missing_turns": analysis["missing_turns"],
    }
    messages = [
        {
            "role": "system",
            "content": (
                "你是面试复盘教练。基于结构化评分写两段简洁结论："
                "comments 为 2-4 句综合评语，suggestions 为 1-5 条可执行改进建议。"
                '只输出 JSON：{"comments": str, '
                '"suggestions": [{"text": str, "turn_index": int|null}]}'
            ),
        },
        {"role": "user", "content": json.dumps(summary, ensure_ascii=False)},
    ]
    try:
        response = chat_with_retry(
            provider or get_provider(), messages, json_mode=True, temperature=0.3
        )
        data = _extract_json(response.content)
        if data and isinstance(data.get("comments"), str):
            raw_suggestions = data.get("suggestions")
            suggestions: list[dict[str, Any]] = []
            if isinstance(raw_suggestions, list):
                for item in raw_suggestions:
                    if isinstance(item, dict) and isinstance(item.get("text"), str):
                        turn_index = item.get("turn_index")
                        suggestions.append(
                            {
                                "text": item["text"],
                                "turn_index": turn_index if isinstance(turn_index, int) else None,
                            }
                        )
            return data["comments"], suggestions
    except Exception as exc:  # 兜底不阻塞报告落地
        logger.warning("报告评语生成失败，使用确定性文案：%s", exc)
    return _fallback_narrative(analysis)


def _render(session: Session, analysis: dict[str, Any]) -> str:
    renderer_cls = RENDERERS.get(RENDERER_NAME)
    if renderer_cls is None:
        raise RuntimeError(f"报告渲染器未注册：{RENDERER_NAME}")
    renderer = renderer_cls()
    return str(renderer.render(session, analysis))


def _persist(
    session: Session,
    analysis: dict[str, Any],
    view: ReportView,
    markdown: str,
    config: rubric_module.Rubric,
    *,
    force: bool,
) -> None:
    directory = report_dir()
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"{session.id}.md"
    if force and target.exists():
        history = directory / "history"
        history.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%dT%H%M%SZ")
        shutil.copy2(target, history / f"{session.id}.{stamp}.md")
    target.write_text(markdown, encoding="utf-8")

    with session_scope() as db:
        session_row = db.get(Session, session.id)
        if session_row is None:
            return
        session_row.report_md_path = str(target)
        session_row.state = SessionState.REPORTED.value
        score = (
            db.query(InterviewScore)
            .filter(InterviewScore.session_id == session.id)
            .first()
        )
        if score is None:
            score = InterviewScore(session_id=session.id)
            db.add(score)
        score.total_score = view.total
        score.dimensions_json = json.dumps(
            {item.key: item.mean for item in view.dimensions}, ensure_ascii=False
        )
        score.weights_json = json.dumps(view.weights, ensure_ascii=False)
        score.rubric_version = config.version
        score.profile_snapshot = json.dumps(view.profile_snapshot, ensure_ascii=False)
        score.scored_turns = sum(1 for turn in view.turns if turn.scores)
        score.failed_turns = len(view.missing_turns)
        score.tokens_in = view.tokens.input
        score.tokens_out = view.tokens.output
        score.summary_md = markdown
        score.report_json = view.model_dump_json()


def load_report(session_id: int) -> ReportView | None:
    with session_scope() as db:
        score = db.query(InterviewScore).filter(InterviewScore.session_id == session_id).first()
        if score is None or not score.report_json:
            return None
        try:
            return ReportView.model_validate_json(score.report_json)
        except ValueError:
            logger.warning("会话 %s 的报告 JSON 无法解析，将重新生成", session_id)
            return None


def ensure_report(
    session_id: int,
    *,
    force: bool = False,
    provider: LLMProvider | None = None,
) -> ReportView | None:
    """幂等生成报告；已存在则直接返回，force=True 时归档旧版后重生成。"""
    if not force:
        cached = load_report(session_id)
        if cached is not None:
            return cached

    with _LOCK:
        if session_id in _GENERATING:
            return None
        _GENERATING.add(session_id)
    try:
        session = engine_service.get_session_for_report(session_id)
        if session is None or session.state not in (
            SessionState.FINISHED.value,
            SessionState.REPORTED.value,
        ):
            return None

        config = rubric_module.load()
        analysis = analyze(session, config)
        comments, suggestions = _narrative(analysis, provider=provider)
        analysis["session_id"] = session.id
        analysis["comments"] = comments
        analysis["suggestions"] = suggestions
        view = ReportView.model_validate(analysis)
        markdown = _render(session, analysis)
        _persist(session, analysis, view, markdown, config, force=force)
        return view
    finally:
        with _LOCK:
            _GENERATING.discard(session_id)


def list_reports() -> list[ReportSummary]:
    summaries: list[ReportSummary] = []
    with session_scope() as db:
        for score in db.query(InterviewScore).order_by(InterviewScore.id.desc()).all():
            if not score.report_json:
                continue
            try:
                data = json.loads(score.report_json)
            except json.JSONDecodeError:
                continue
            dimensions = {
                str(item.get("key")): float(item.get("mean", 0.0))
                for item in data.get("dimensions", [])
                if isinstance(item, dict)
            }
            summaries.append(
                ReportSummary(
                    session_id=score.session_id,
                    generated_at=data.get("generated_at") or datetime.now(),
                    total=score.total_score,
                    dimensions=dimensions,
                )
            )
    return summaries


__all__ = [
    "analyze",
    "ensure_report",
    "is_generating",
    "list_reports",
    "load_report",
]
