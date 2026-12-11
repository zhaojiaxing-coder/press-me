"""出题与追问策略协议。

契约见 openspec/specs/interview-engine/spec.md「出题策略可插拔」：
- 引擎核心（session.py）只依赖本协议，不含任何具体选题规则；
- 新增策略 = 新实现 + STRATEGIES 注册表登记，核心零修改。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from pressme.bank.models import Question
from pressme.engine.models import Session, Turn


class Strategy(Protocol):
    """面试策略协议。"""

    name: str

    def next_question(self, session: Session, asked_ids: set[int]) -> Question | None:
        """选出下一道新题；无可选题时返回 None（触发收尾）。"""
        ...

    def follow_up(
        self, session: Session, turn: Turn, verdict: dict[str, object]
    ) -> str | None:
        """基于本轮评估生成追问；返回 None 表示不追问。"""
        ...

    def closing_question(self, session: Session) -> str:
        """收尾提问。"""
        ...


STRATEGIES: dict[str, type] = {}


def register_strategy(name: str) -> Callable[[type], type]:
    def wrapper(cls: type) -> type:
        STRATEGIES[name] = cls
        return cls

    return wrapper


def build_verdict_prompt(turn: Turn, rubric: dict[str, object]) -> list[dict[str, str]]:
    """构造评估 prompt 的共享实现——策略间只改 persona，不改判分结构。"""

    del turn, rubric  # 占位：实现阶段补齐
    return []
