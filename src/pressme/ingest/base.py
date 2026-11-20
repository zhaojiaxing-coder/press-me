"""语料导入器协议。

契约见 openspec/specs/question-bank/spec.md：
- 三个内置通道（local_file / feishu_doc / web_url）实现同一协议；
- 新增来源 = 新实现 + IMPORTERS 注册表登记，下游检索与引擎零修改。

失败分两层（规格「本地文件导入」）：
- 文件级失败：不可读、格式非法、切不出任何题目 → 抛 ImporterError，不写任何数据；
- 条目级失败：个别题目缺题干等 → 收集进 ParseOutcome.failures，其余照常入库。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, TypeVar


@dataclass(frozen=True)
class RawQuestion:
    """解析阶段的中间产物，落库前统一转 models.Question。"""

    title: str
    body: str
    answer: str | None = None
    topic: str = "未分类"
    difficulty: str = "medium"
    tags: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ParseFailure:
    """条目级失败：位置 + 原因，供 CLI / HTTP 逐条报告。"""

    where: str
    reason: str


@dataclass(frozen=True)
class ParseOutcome:
    topic: str
    questions: tuple[RawQuestion, ...]
    failures: tuple[ParseFailure, ...] = field(default_factory=tuple)


class Importer(Protocol):
    """导入器协议：把一种来源解析为题目集合。"""

    name: str

    def parse(self, source: str | Path) -> ParseOutcome:
        """解析来源。文件级失败抛 ImporterError；条目级失败进 ParseOutcome.failures。"""
        ...


class ImporterError(Exception):
    """导入失败统一异常（文件级）。"""


IMPORTERS: dict[str, type] = {}


_T = TypeVar("_T", bound=type)


def register_importer(name: str) -> Callable[[_T], _T]:
    """导入器注册装饰器：@register_importer("local_file")。"""

    def wrapper(cls: _T) -> _T:
        IMPORTERS[name] = cls
        return cls

    return wrapper


def as_questions(outcome: ParseOutcome) -> Iterable[RawQuestion]:
    return outcome.questions
