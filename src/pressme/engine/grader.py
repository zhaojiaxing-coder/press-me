"""结构化 rubric 评估：一次模型调用同时产出分数、决策与反馈。

契约见 interview-engine「结构化评估（rubric）」：
- 维度、分制、反馈长度与阈值只从 `engine.rubric` 读取，不硬编码维度名；
- 每轮只发起一次模型调用（网络级重试除外）；解析失败至多再试 2 次；
- 仍失败返回 None，由状态机标 `evaluation_failed` 并保守换题。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from pressme.core.config import settings
from pressme.engine import rubric as rubric_module
from pressme.engine.models import Session, Turn
from pressme.engine.types.base import InterviewType
from pressme.llm import ChatResponse, LLMError, LLMProvider, chat_with_retry, get_provider

logger = logging.getLogger(__name__)

ALLOWED_DECISIONS = frozenset({"follow_up", "next_question", "finish"})
PARSE_RETRIES = 2


class ContextOverflowError(Exception):
    """system + 当前题 + 当前回答本身已超上下文预算（本轮无法评估）。"""


@dataclass(frozen=True)
class Verdict:
    scores: dict[str, float] = field(default_factory=dict)
    decision: str = "next_question"
    reason: str = ""
    feedback: str = ""
    follow_up_question: str | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    tokens_estimated: bool = True


def estimate_tokens(text: str) -> int:
    """字符数估算。无 tokenizer 依赖，宁高勿低（中文约 1.5–2 字/token）。"""
    return 0 if not text else max(1, len(text) // 2)


def _system_prompt(interview_type: InterviewType, config: rubric_module.Rubric) -> str:
    lines = [
        interview_type.persona,
        "",
        f"评分维度（{config.scale_min}-{config.scale_max} 分）：",
    ]
    for dim in config.dimensions:
        lines.append(f"- {dim.key}（{dim.display}）：{dim.prompt_hint}")
    lines.extend(
        [
            "",
            "只输出一个 JSON 对象，不要 markdown 代码块，字段：",
            '{"scores": {维度key: 分数}, "decision": "follow_up|next_question|finish", '
            '"reason": "判定依据", "feedback": "给候选人的当轮反馈", '
            '"follow_up_question": "追问文本（decision=follow_up 时必填）"}',
            f"feedback 为 {config.feedback_min_chars}-{config.feedback_max_chars} 字。",
        ]
    )
    return "\n".join(lines)


@dataclass
class _Entry:
    turn: Turn
    compressed: bool = False


def _turn_line(entry: _Entry) -> str:
    turn = entry.turn
    if entry.compressed:
        return f"第{turn.turn_index}轮（摘要）：{_first_sentence(turn.question_text)}"
    lines = [f"第{turn.turn_index}轮 问：{turn.question_text}"]
    if turn.answer_text:
        lines.append(f"答：{turn.answer_text}")
    scores = _load_scores(turn)
    if scores:
        lines.append(f"当轮评估：{scores}，决策 {turn.decision or '无'}")
    return "\n".join(lines)


def _first_sentence(text: str) -> str:
    return text.strip().split("\n")[0][:80]


def _load_scores(turn: Turn) -> dict[str, float]:
    if not turn.scores_json:
        return {}
    try:
        raw = json.loads(turn.scores_json)
    except json.JSONDecodeError:
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(key): float(value) for key, value in raw.items() if isinstance(value, (int, float))}


def _render_user_text(
    profile_text: str | None,
    entries: list[_Entry],
    current_turn: Turn,
    answer: str,
) -> str:
    parts: list[str] = []
    if profile_text:
        parts.append(f"【候选人画像】\n{profile_text}")
    if entries:
        parts.append("【最近对话】\n" + "\n\n".join(_turn_line(entry) for entry in entries))
    parts.append(f"【当前题目】\n{current_turn.question_text}")
    parts.append(f"【候选人回答】\n{answer}")
    return "\n\n".join(parts)


def _drop_earliest_followup(entries: list[_Entry]) -> bool:
    for index, entry in enumerate(entries):
        if entry.turn.parent_turn_id is not None:
            entries.pop(index)
            return True
    return False


def _compress_earliest(entries: list[_Entry]) -> bool:
    for entry in entries:
        if not entry.compressed:
            entry.compressed = True
            return True
    return False


def build_messages(
    session: Session,
    current_turn: Turn,
    answer: str,
    *,
    interview_type: InterviewType,
    profile_text: str | None,
    config: rubric_module.Rubric,
) -> list[dict[str, str]]:
    """按固定顺序组装：system → 画像摘要 → 最近 K 轮 → 当前题与回答。

    超预算时按规格顺序降级：丢最早追问 → 压缩更早轮次 → 只留 system+当前题+回答。
    若当前题与回答本身已超预算，抛 ContextOverflowError。
    """
    system_text = _system_prompt(interview_type, config)
    budget = settings.max_context_tokens
    fixed = estimate_tokens(system_text) + estimate_tokens(
        f"【当前题目】\n{current_turn.question_text}\n\n【候选人回答】\n{answer}"
    )
    if fixed > budget:
        raise ContextOverflowError(
            f"当前题目与回答约 {fixed} token，超过上下文上限 {budget}，"
            "请缩短回答后重新提交"
        )

    completed = [
        turn
        for turn in session.turns
        if turn.id != current_turn.id and turn.answer_text
    ]
    entries = [_Entry(turn=turn) for turn in completed[-settings.max_context_turns :]]

    while True:
        user_text = _render_user_text(profile_text, entries, current_turn, answer)
        if estimate_tokens(system_text) + estimate_tokens(user_text) <= budget:
            break
        if _drop_earliest_followup(entries):
            continue
        if _compress_earliest(entries):
            continue
        if entries:
            entries.pop(0)
            continue
        raise ContextOverflowError(
            f"画像、当前题与回答约 {fixed} token，超过上下文上限 {budget}，"
            "请缩短回答后重新提交"
        )

    return [
        {"role": "system", "content": system_text},
        {"role": "user", "content": user_text},
    ]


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


def parse_verdict(raw: str, config: rubric_module.Rubric) -> Verdict | None:
    """解析并校验模型输出；维度缺失/越界或决策非法即视为不可解析。"""
    data = _extract_json(raw)
    if data is None:
        return None

    scores_raw = data.get("scores")
    if not isinstance(scores_raw, dict):
        return None
    scores: dict[str, float] = {}
    for dim in config.dimensions:
        value = scores_raw.get(dim.key)
        if not isinstance(value, (int, float)):
            return None
        score = float(value)
        if not config.scale_min <= score <= config.scale_max:
            return None
        scores[dim.key] = score

    decision = data.get("decision")
    if decision not in ALLOWED_DECISIONS:
        return None
    reason = str(data.get("reason") or "")
    feedback = str(data.get("feedback") or "")
    follow_up = data.get("follow_up_question")
    follow_up_question = str(follow_up).strip() if follow_up else None
    if decision == "follow_up" and not follow_up_question:
        decision = "next_question"
        reason = f"{reason}；追问文本缺失，按换题兜底".strip("；")

    if not config.feedback_min_chars <= len(feedback) <= config.feedback_max_chars:
        logger.warning(
            "反馈长度 %d 不在 %d-%d 区间（仅告警，不重试不截断）",
            len(feedback),
            config.feedback_min_chars,
            config.feedback_max_chars,
        )
    return Verdict(
        scores=scores,
        decision=str(decision),
        reason=reason,
        feedback=feedback,
        follow_up_question=follow_up_question,
    )


def _usage(response: ChatResponse, messages: list[dict[str, str]]) -> tuple[int, int, bool]:
    raw = response.raw if isinstance(response.raw, dict) else {}
    usage = raw.get("usage")
    if isinstance(usage, dict):
        prompt = usage.get("prompt_tokens", usage.get("input_tokens"))
        completion = usage.get("completion_tokens", usage.get("output_tokens"))
        if isinstance(prompt, int) and isinstance(completion, int):
            return prompt, completion, False
    return (
        estimate_tokens(json.dumps(messages, ensure_ascii=False)),
        estimate_tokens(response.content),
        True,
    )


def grade(
    session: Session,
    current_turn: Turn,
    answer: str,
    *,
    interview_type: InterviewType,
    profile_text: str | None,
    config: rubric_module.Rubric,
    provider: LLMProvider | None = None,
) -> Verdict | None:
    """评估一轮回答；不可解析或调用失败返回 None（不抛错，面试不中断）。"""
    messages = build_messages(
        session,
        current_turn,
        answer,
        interview_type=interview_type,
        profile_text=profile_text,
        config=config,
    )
    try:
        resolved = provider or get_provider()
    except LLMError as exc:
        logger.warning("无法取得 LLM 供应商：%s", exc)
        return None
    for attempt in range(PARSE_RETRIES + 1):
        try:
            response = chat_with_retry(resolved, messages, json_mode=True, temperature=0.2)
        except LLMError as exc:
            logger.warning("评估调用失败（attempt=%d）：%s", attempt + 1, exc)
            return None
        verdict = parse_verdict(response.content, config)
        if verdict is not None:
            tokens_in, tokens_out, estimated = _usage(response, messages)
            return Verdict(
                scores=verdict.scores,
                decision=verdict.decision,
                reason=verdict.reason,
                feedback=verdict.feedback,
                follow_up_question=verdict.follow_up_question,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                tokens_estimated=estimated,
            )
        logger.warning(
            "评估输出不可解析（attempt=%d）：%s", attempt + 1, response.content[:160]
        )
    return None
