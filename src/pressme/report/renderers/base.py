"""报告渲染器协议。

契约见 openspec/specs/report/spec.md：
- 报告以 Markdown 持久化，渲染器可替换；
- 新增格式（HTML / PDF）= 新实现 + RENDERERS 注册。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from pressme.engine.models import Session


class ReportRenderer(Protocol):
    name: str
    extension: str

    def render(self, session: Session, analysis: dict[str, object]) -> str:
        """把会话与分析结果渲染为目标格式文本。"""
        ...


RENDERERS: dict[str, type] = {}


def register_renderer(name: str) -> Callable[[type], type]:
    def wrapper(cls: type) -> type:
        RENDERERS[name] = cls
        return cls

    return wrapper
