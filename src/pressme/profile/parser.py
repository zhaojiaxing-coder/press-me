"""PDF 文本提取与确定性简历解析。

隐私红线：这里只使用 pypdf 在本地读取文本，不调用 LLM、EmbeddingProvider
或任何 HTTP 客户端。启发式解析的结果供人工核对，可通过画像页 JSON 校正。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from pressme.profile.schemas import Education, Project

_NO_TEXT_MESSAGE = "无法提取文本，请提供文本版简历"


@dataclass(frozen=True)
class ParsedProfile:
    raw_text: str
    skills: list[str]
    projects: list[Project]
    education: Education


_SECTION_ALIASES = {
    "技能": "skills",
    "专业技能": "skills",
    "技能清单": "skills",
    "技术栈": "skills",
    "项目": "projects",
    "项目经历": "projects",
    "项目经验": "projects",
    "教育": "education",
    "教育经历": "education",
    "教育背景": "education",
}
_SECTION = re.compile(
    r"^\s*(?:#+\s*)?(专业技能|技能清单|技能|技术栈|项目经历|项目经验|项目|"
    r"教育背景|教育经历|教育)\s*[:：]?\s*(.*)$"
)
_BULLET = re.compile(r"^\s*(?:[-*•●▪◦·]|\d+[.、)])\s*")
_PROJECT_NAME = re.compile(r"^(?:项目名称|项目|名称)\s*[:：]\s*(.+)$")
_DESCRIPTION = re.compile(r"^(?:项目描述|项目简介|描述|简介)\s*[:：]\s*(.*)$")
_TECH_STACK = re.compile(r"^(?:技术栈|技术选型|相关技术|技术)\s*[:：]\s*(.*)$")
_HIGHLIGHTS = re.compile(
    r"^(?:项目亮点|项目职责|主要职责|工作内容|个人贡献|亮点|职责)\s*[:：]\s*(.*)$"
)
_EDUCATION_FIELDS = {
    "学校": "school",
    "院校": "school",
    "学校名称": "school",
    "专业": "major",
    "专业名称": "major",
    "学历": "degree",
    "学位": "degree",
    "毕业时间": "graduation",
    "毕业": "graduation",
}


class ProfileImportError(Exception):
    """简历路径、格式或 PDF 内容不可读（HTTP 400）。"""


class NoTextLayerError(Exception):
    """PDF 没有文本层（HTTP 422）。"""

    def __init__(self) -> None:
        super().__init__(_NO_TEXT_MESSAGE)


def extract_pdf_text(path: Path) -> str:
    """本地提取 PDF 文本层；扫描件得到空串，由导入入口统一报 422。"""
    try:
        reader = PdfReader(str(path))
        if reader.is_encrypted:
            # 仅尝试无密码加密文档；有密码的简历不猜测、不绕过
            reader.decrypt("")
        return "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    except (OSError, PdfReadError, ValueError) as exc:
        raise ProfileImportError(f"PDF 读取失败：{path}（{exc}）") from exc


def parse_resume(raw_text: str) -> ParsedProfile:
    """把常见中文简历小节解析为结构；识别不了的内容保留在 raw_text，不编造。"""
    text = raw_text.strip()
    if not text:
        raise NoTextLayerError()

    sections = _split_sections(text)
    return ParsedProfile(
        raw_text=text,
        skills=_parse_skills(sections.get("skills", [])),
        projects=_parse_projects(sections.get("projects", [])),
        education=_parse_education(sections.get("education", [])),
    )


def _split_sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        heading = _SECTION.match(line)
        if heading:
            label = heading.group(1)
            # 项目内的「技术栈：Java」是项目字段，不是全局技能小节；
            # 只有在非项目上下文里才把技术栈当作 section 标题。
            if not (current == "projects" and label == "技术栈"):
                current = _SECTION_ALIASES[label]
                sections.setdefault(current, [])
                remainder = heading.group(2).strip()
                if remainder:
                    sections[current].append(remainder)
                continue
        if current:
            sections[current].append(line)
    return sections


def _unique(parts: list[str]) -> list[str]:
    return list(dict.fromkeys(part for part in (item.strip() for item in parts) if part))


def _split_list(text: str) -> list[str]:
    return _unique(re.split(r"[,，、;；|]+", text))


def _parse_skills(lines: list[str]) -> list[str]:
    skills: list[str] = []
    for raw_line in lines:
        line = _BULLET.sub("", raw_line).strip()
        if not line:
            continue
        # 「技能清单：Java、Redis」的余下部分已按普通行传入；
        # 对「语言：Java、Python」保留标签，避免把不明内容误归为技能名。
        skills.extend(_split_list(line))
    return _unique(skills)


def _new_project(name: str) -> dict[str, object]:
    return {"name": name.strip(), "description": "", "tech_stack": [], "highlights": []}


def _parse_projects(lines: list[str]) -> list[Project]:
    projects: list[dict[str, object]] = []
    current: dict[str, object] | None = None
    highlight_mode = False

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue

        name = _PROJECT_NAME.match(line)
        if name:
            current = _new_project(name.group(1))
            projects.append(current)
            highlight_mode = False
            continue

        description = _DESCRIPTION.match(line)
        if description and current is not None:
            current["description"] = description.group(1).strip()
            highlight_mode = False
            continue

        tech_stack = _TECH_STACK.match(line)
        if tech_stack and current is not None:
            current["tech_stack"] = _split_list(tech_stack.group(1))
            highlight_mode = False
            continue

        highlights = _HIGHLIGHTS.match(line)
        if highlights and current is not None:
            highlight_mode = True
            if highlights.group(1).strip():
                _highlights(current).append(highlights.group(1).strip())
            continue

        is_bullet = bool(_BULLET.match(line))
        content = _BULLET.sub("", line).strip()
        if current is None or (not is_bullet and _looks_like_project_title(line, current)):
            current = _new_project(content)
            projects.append(current)
            highlight_mode = False
        elif is_bullet or highlight_mode:
            _highlights(current).append(content)
        elif not current["description"]:
            current["description"] = content
        else:
            _highlights(current).append(content)

    return [Project.model_validate(project) for project in projects if project["name"]]


def _highlights(project: dict[str, object]) -> list[str]:
    value = project["highlights"]
    assert isinstance(value, list)
    return value


def _looks_like_project_title(line: str, current: dict[str, object]) -> bool:
    """无「项目名称」标签时，仅在已有项目内容后识别下一个短标题。"""
    has_content = bool(
        current["description"] or current["tech_stack"] or current["highlights"]
    )
    return has_content and len(line) <= 60 and not re.search(r"[。；;]$", line)


def _parse_education(lines: list[str]) -> Education:
    values: dict[str, str] = {}
    for line in lines:
        match = re.match(
            r"^(学校名称|毕业时间|学校|院校|专业名称|专业|学历|学位|毕业)\s*[:：]\s*(.*)$",
            line,
        )
        if match:
            values[_EDUCATION_FIELDS[match.group(1)]] = match.group(2).strip()
    return Education(**values)
