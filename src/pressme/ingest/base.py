"""语料导入器协议。

契约见 openspec/specs/question-bank/spec.md：
- 三个内置通道（local_file / feishu_doc / web_url）实现同一协议；
- 新增来源 = 新实现 + IMPORTERS 注册表登记，下游检索与引擎零修改。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class RawQuestion:
    """解析阶段的中间产物，落库前统一转 models.Question。"""

    title: str
    body: str
    answer: str | None = None
    topic: str = "未分类"
    difficulty: str = "medium"
    tags: tuple[str, ...] = field(default_factory=tuple)


class Importer(Protocol):
    """导入器协议：把一种来源解析为 RawQuestion 序列。"""

    name: str

    def parse(self, source: str | Path) -> Iterable[RawQuestion]:
        """解析来源，产出题目。解析失败时抛 ImporterError，不写半成品。"""
        ...


class ImporterError(Exception):
    """导入失败统一异常。"""


IMPORTERS: dict[str, type] = {}


def register_importer(name: str) -> object:
    """导入器注册装饰器：@register_importer("feishu_doc")。"""

    def wrapper(cls: type) -> type:
        IMPORTERS[name] = cls
        return cls

    return wrapper
