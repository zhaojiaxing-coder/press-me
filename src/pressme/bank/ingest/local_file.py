"""本地 md / xml 题库导入。

规格见 openspec/specs/question-bank/spec.md「本地文件导入」：
- md：按标题层级切题，二级及以下标题为题干开头，其后正文为 body；
  出现 `答案：` / `答：` / `**答案**：` 行时，其后文本为 answer；
- xml：按既有标签切分，支持 <question>/<q>，字段取子元素或属性；
- 专题名：front matter `topic` → 首个一级标题 → 文件名（去扩展名）。
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from pressme.bank.ingest.base import (
    ImporterError,
    ParseFailure,
    ParseOutcome,
    RawQuestion,
    register_importer,
)

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_ANSWER_MARK = re.compile(
    r"^\s*(?:\*\*)?\s*(?:答案|答|参考答案)\s*(?:\*\*)?\s*[:：]\s*(.*)$"
)
_FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_QUESTION_TAGS = {"question", "q", "item"}
_TITLE_TAGS = ("title", "name", "stem")
_BODY_TAGS = ("body", "content", "text", "question")
_ANSWER_TAGS = ("answer", "a", "solution")
_DIFFICULTIES = frozenset({"easy", "medium", "hard"})


def _split_front_matter(text: str) -> tuple[dict[str, str], str]:
    match = _FRONT_MATTER.match(text)
    if not match:
        return {}, text

    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip().strip("\"'")
    return meta, text[match.end() :]


def parse_markdown(text: str, *, stem: str, origin: str | None = None) -> ParseOutcome:
    """md 切题：h1 作专题，h2 及以下标题作题目边界，`答案：` 之后为 answer。

    URL 通道把网页正文转成同样的「# 标题 + 正文」结构后复用本函数，
    保证三条导入通道的切题口径只有一份实现。
    """
    meta, body_text = _split_front_matter(text)
    topic = meta.get("topic", "").strip()
    label = origin or stem

    blocks: list[tuple[str, list[str]]] = []
    for line in body_text.splitlines():
        heading = _HEADING.match(line)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2).strip()
            if level == 1:
                topic = topic or title
                continue
            blocks.append((title, []))
            continue
        if blocks:
            blocks[-1][1].append(line)

    if not blocks:
        raise ImporterError(f"未切分出任何题目：{label}（需要二级及以下标题作为题边界）")

    questions: list[RawQuestion] = []
    failures: list[ParseFailure] = []
    resolved_topic = topic or stem

    for title, lines in blocks:
        body_lines: list[str] = []
        answer_lines: list[str] = []
        saw_mark = False

        for line in lines:
            mark = _ANSWER_MARK.match(line)
            if mark and not saw_mark:
                saw_mark = True
                if mark.group(1).strip():
                    answer_lines.append(mark.group(1).strip())
                continue
            (answer_lines if saw_mark else body_lines).append(line)

        body = "\n".join(line for line in body_lines).strip()
        answer = "\n".join(line for line in answer_lines).strip()

        if not title:
            failures.append(ParseFailure(where="<heading>", reason="题目标题为空"))
            continue

        questions.append(
            RawQuestion(
                title=title,
                body=body or title,
                answer=answer or None,
                topic=meta.get("topic", resolved_topic) or resolved_topic,
                tags=tuple(t.strip() for t in meta.get("tags", "").split(",") if t.strip()),
            )
        )

    return ParseOutcome(topic=resolved_topic, questions=tuple(questions), failures=tuple(failures))


@register_importer("local_file")
class LocalFileImporter:
    """md / xml 双格式导入器。"""

    name = "local_file"

    def parse(self, source: str | Path) -> ParseOutcome:
        path = Path(source)
        if not path.is_file():
            raise ImporterError(f"文件不存在或不可读：{path}")

        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ImporterError(f"读取失败：{path}（{exc}）") from exc

        suffix = path.suffix.lower()
        if suffix in {".md", ".markdown"}:
            return self._parse_markdown(text, path)
        if suffix == ".xml":
            return self._parse_xml(text, path)
        raise ImporterError(f"不支持的文件类型：{suffix or '(无扩展名)'}（仅 .md / .xml）")

    # ---------- markdown ----------

    def _parse_markdown(self, text: str, path: Path) -> ParseOutcome:
        return parse_markdown(text, stem=path.stem, origin=str(path))

    # ---------- xml ----------

    def _parse_xml(self, text: str, path: Path) -> ParseOutcome:
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            raise ImporterError(f"XML 解析失败：{path}（{exc}）") from exc

        nodes = [
            element
            for element in root.iter()
            if isinstance(element.tag, str) and element.tag.lower() in _QUESTION_TAGS
        ]
        if not nodes:
            raise ImporterError(f"XML 中未找到题目标签：{path}（支持 {sorted(_QUESTION_TAGS)}）")

        topic = (root.get("topic") or path.stem).strip()
        questions: list[RawQuestion] = []
        failures: list[ParseFailure] = []

        for index, node in enumerate(nodes, start=1):
            title = self._pick(node, _TITLE_TAGS)
            body = self._pick(node, _BODY_TAGS)
            answer = self._pick(node, _ANSWER_TAGS)
            where = f"<{node.tag}> #{index}"

            if not title:
                failures.append(ParseFailure(where=where, reason="缺少 title"))
                continue

            difficulty = (node.get("difficulty") or "medium").strip().lower()
            if difficulty not in _DIFFICULTIES:
                failures.append(
                    ParseFailure(
                        where=where, reason=f"difficulty 非法：{difficulty}（限 easy/medium/hard）"
                    )
                )
                continue

            questions.append(
                RawQuestion(
                    title=title,
                    body=body or title,
                    answer=answer or None,
                    topic=(node.get("topic") or topic).strip(),
                    difficulty=difficulty,
                    tags=tuple(t.strip() for t in (node.get("tags") or "").split(",") if t.strip()),
                )
            )

        return ParseOutcome(topic=topic, questions=tuple(questions), failures=tuple(failures))

    @staticmethod
    def _pick(node: ET.Element, tags: tuple[str, ...]) -> str:
        for tag in tags:
            value = node.get(tag)
            if value and value.strip():
                return value.strip()
        for child in node:
            if isinstance(child.tag, str) and child.tag.lower() in tags:
                text = "".join(child.itertext()).strip()
                if text:
                    return text
        # <q>题面</q> 这类把题干直接放在节点文本里的写法
        if not [c for c in node if isinstance(c.tag, str)]:
            return "".join(node.itertext()).strip()
        return ""
