"""报告渲染器注册表：新增格式 = 新文件 + `@register_renderer`。"""

from __future__ import annotations

from pressme.report.renderers import markdown as _markdown  # noqa: F401  注册默认渲染器
from pressme.report.renderers.base import RENDERERS, ReportRenderer, register_renderer

__all__ = ["RENDERERS", "ReportRenderer", "register_renderer"]
