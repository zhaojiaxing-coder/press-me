"""出题策略注册表：新增策略 = 新文件 + `@register_strategy`。"""

from __future__ import annotations

from typing import cast

from pressme.engine.strategies import skill_first as _skill_first  # noqa: F401  注册默认策略
from pressme.engine.strategies.base import STRATEGIES, Strategy, register_strategy


def build_strategy(name: str) -> Strategy:
    factory = STRATEGIES.get(name)
    if factory is None:
        raise ValueError(
            f"未知出题策略：{name}（可选：{', '.join(sorted(STRATEGIES))}）"
        )
    return cast(Strategy, factory())


__all__ = ["STRATEGIES", "Strategy", "build_strategy", "register_strategy"]
