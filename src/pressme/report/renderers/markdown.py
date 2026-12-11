"""默认 Markdown 渲染器（扩展点 #8：新增格式 = 新文件 + 注册）。"""

from __future__ import annotations

from typing import Any

from pressme.engine.models import Session
from pressme.report.renderers.base import register_renderer


def _fmt(value: float) -> str:
    return f"{value:.2f}"


@register_renderer("markdown")
class MarkdownRenderer:
    name = "markdown"
    extension = "md"

    def render(self, session: Session, analysis: dict[str, object]) -> str:
        data: dict[str, Any] = analysis
        lines = [
            f"# 面试报告 · 会话 #{session.id}",
            "",
            f"> 生成时间：{data.get('generated_at', '')} · "
            f"面试类型：{session.interview_type} · 策略：{session.strategy}",
            "",
            "## 总分",
            "",
            f"**{_fmt(float(data.get('total', 0.0)))}** 分（维度加权平均）",
            "",
            "| 维度 | 均分 | 权重 |",
            "| --- | ---: | ---: |",
        ]
        for dim in data.get("dimensions", []):
            lines.append(f"| {dim['display']} | {_fmt(float(dim['mean']))} | {dim['weight']} |")

        lines.extend(
            [
                "",
                "## 专题强弱项",
                "",
                "| 专题 | 有效轮次 | 弱项 | 强项 | 样本不足 |",
                "| --- | ---: | --- | --- | --- |",
            ]
        )
        for topic in data.get("topics", []):
            weak = "、".join(topic.get("weak", [])) or "—"
            strong = "、".join(topic.get("strong", [])) or "—"
            insufficient = "、".join(topic.get("insufficient", [])) or "—"
            lines.append(
                f"| {topic['topic']} | {topic.get('samples', 0)} | "
                f"{weak} | {strong} | {insufficient} |"
            )

        lines.extend(
            ["", "## 逐轮摘要", "", "| 轮次 | 题目 | 决策 | 分数 |", "| ---: | --- | --- | --- |"]
        )
        for turn in data.get("turns", []):
            scores = turn.get("scores")
            score_text = (
                "、".join(f"{key} {value}" for key, value in scores.items()) if scores else "—"
            )
            question = str(turn.get("question", "")).split("\n")[0]
            lines.append(
                f"| {turn['turn_index']} | {question} | "
                f"{turn.get('decision') or '—'} | {score_text} |"
            )

        lines.extend(["", "## 面试官综合评语", "", str(data.get("comments") or "无"), ""])
        suggestions = data.get("suggestions", [])
        lines.extend(["## 改进建议", ""])
        if suggestions:
            for item in suggestions:
                suffix = f"（第 {item['turn_index']} 轮）" if item.get("turn_index") else ""
                lines.append(f"- {item['text']}{suffix}")
        else:
            lines.append("无")

        missing = data.get("missing_turns", [])
        if missing:
            lines.extend(
                [
                    "",
                    "## 数据缺失",
                    "",
                    f"第 {'、'.join(str(i) for i in missing)} 轮评估缺失，未计入均分。",
                ]
            )

        coverage = data.get("coverage", {})
        tokens = data.get("tokens", {})
        lines.extend(
            [
                "",
                "## 覆盖与用量",
                "",
                f"- 覆盖主问题：{coverage.get('asked', 0)}"
                + ("（题库覆盖不足）" if coverage.get("exhausted") else ""),
                f"- 本场 token：输入 {tokens.get('input', 0)} · "
                f"输出 {tokens.get('output', 0)}",
            ]
        )
        estimated = tokens.get("estimated_turns", [])
        if estimated:
            lines.append(f"- 估算轮次：第 {'、'.join(str(i) for i in estimated)} 轮")
        lines.append("")
        return "\n".join(lines)
