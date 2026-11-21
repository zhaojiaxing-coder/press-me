"""本地简历解析：中文小节、项目结构、教育信息与空文本层。"""

from __future__ import annotations

from pathlib import Path

import pytest

from pressme.profile.parser import NoTextLayerError, parse_resume

RESUME = (Path(__file__).parents[1] / "fixtures" / "resume.txt").read_text(encoding="utf-8")


def test_parse_chinese_resume_sections() -> None:
    parsed = parse_resume(RESUME)

    assert parsed.skills == ["Java", "Python", "Spring Boot", "Redis", "Kafka"]
    assert len(parsed.projects) == 2

    first, second = parsed.projects
    assert first.name == "校园跑腿平台"
    assert first.description == "面向校园场景的任务发布与接单系统"
    assert first.tech_stack == ["Java", "Spring Boot", "MySQL"]
    assert first.highlights == ["实现派单算法与状态机", "支撑 300+ 条后端测试"]
    assert second.name == "开源 CLI"
    assert second.tech_stack == ["TypeScript", "Node.js"]
    assert second.highlights == ["完成插件机制"]

    assert parsed.education.school == "示例大学"
    assert parsed.education.major == "软件工程"
    assert parsed.education.degree == "本科"
    assert parsed.education.graduation == "2026-06"


def test_parse_supports_unlabelled_project_titles_and_deduplicates_skills() -> None:
    parsed = parse_resume(
        """技能：Java、Redis、Java
项目经验
订单系统
描述：订单履约
技术栈：Java、MySQL
- 处理幂等写入
调度平台
描述：任务调度
技术栈：Python
"""
    )

    assert parsed.skills == ["Java", "Redis"]
    assert [project.name for project in parsed.projects] == ["订单系统", "调度平台"]
    assert parsed.projects[0].highlights == ["处理幂等写入"]


def test_unknown_content_is_not_invented_into_profile() -> None:
    parsed = parse_resume("张三\n电话：123456789")

    assert parsed.raw_text == "张三\n电话：123456789"
    assert parsed.skills == []
    assert parsed.projects == []
    assert parsed.education.school == ""


def test_blank_text_is_scanning_pdf_error() -> None:
    with pytest.raises(NoTextLayerError, match="无法提取文本"):
        parse_resume(" \n ")
