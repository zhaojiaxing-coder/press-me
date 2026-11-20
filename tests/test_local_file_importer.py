"""本地导入器：md/xml 切题、专题解析、两层失败语义。"""

from __future__ import annotations

from pathlib import Path

import pytest

from pressme.ingest.base import ImporterError
from pressme.ingest.local_file import LocalFileImporter

FIXTURES = Path(__file__).parent / "fixtures"


def test_markdown_splits_by_heading_and_reads_front_matter() -> None:
    outcome = LocalFileImporter().parse(FIXTURES / "jvm.md")

    assert outcome.topic == "JVM"
    assert len(outcome.questions) == 3
    assert outcome.failures == ()

    first = outcome.questions[0]
    assert first.title == "说一下 JVM 运行时数据区的划分"
    assert "哪些线程共享" in first.body
    assert first.answer is not None and first.answer.startswith("线程私有")
    assert first.topic == "JVM"
    assert first.tags == ("内存", "GC")


def test_markdown_section_with_body_keeps_it() -> None:
    outcome = LocalFileImporter().parse(FIXTURES / "jvm.md")
    third = outcome.questions[2]

    assert third.title == "什么是 TLAB"
    assert third.body.startswith("线程本地分配缓冲")
    assert third.answer is None


def test_markdown_empty_section_falls_back_to_heading() -> None:
    """只有标题、正文为空时 body 退回标题：body 非空是 Domain Model 的硬约束。"""
    tmp = FIXTURES / "_tmp_empty_section.md"
    tmp.write_text("## 什么是索引下推\n\n答案：把 where 条件下推到存储引擎。\n", encoding="utf-8")
    try:
        question = LocalFileImporter().parse(tmp).questions[0]
        assert question.body == "什么是索引下推"
        assert question.answer is not None and question.answer.startswith("把 where")
    finally:
        tmp.unlink(missing_ok=True)


def test_xml_reports_item_level_failure_without_aborting() -> None:
    outcome = LocalFileImporter().parse(FIXTURES / "redis.xml")

    assert outcome.topic == "Redis"
    assert [item.title for item in outcome.questions] == ["缓存穿透怎么解决", "缓存雪崩怎么解决"]
    assert len(outcome.failures) == 1
    assert "缺少 title" in outcome.failures[0].reason


def test_xml_invalid_difficulty_is_item_level_failure() -> None:
    """difficulty 是 Domain Model 的枚举约束：非法值按条目级失败报告，不污染库。"""
    tmp = FIXTURES / "_tmp_bad_difficulty.xml"
    tmp.write_text(
        '<bank topic="Redis">'
        "<question><title>缓存穿透</title><body>布隆过滤器</body></question>"
        '<question difficulty="expert"><title>缓存雪崩</title><body>随机过期</body></question>'
        "</bank>",
        encoding="utf-8",
    )
    try:
        outcome = LocalFileImporter().parse(tmp)
        assert [item.title for item in outcome.questions] == ["缓存穿透"]
        assert len(outcome.failures) == 1
        assert "difficulty" in outcome.failures[0].reason
    finally:
        tmp.unlink(missing_ok=True)


def test_markdown_without_headings_is_file_level_failure() -> None:
    with pytest.raises(ImporterError, match="未切分出任何题目"):
        LocalFileImporter().parse(FIXTURES / "empty.md")


def test_missing_file_and_unsupported_suffix_are_file_level_failures() -> None:
    with pytest.raises(ImporterError, match="文件不存在"):
        LocalFileImporter().parse(FIXTURES / "nope.md")

    with pytest.raises(ImporterError, match="不支持的文件类型"):
        LocalFileImporter().parse(Path(__file__))


def test_topic_falls_back_to_filename() -> None:
    importer = LocalFileImporter()
    text = "## 什么是索引下推\n\nwhere 条件下推到存储引擎。\n"
    tmp = Path(__file__).parent / "fixtures" / "_tmp_no_meta.md"
    tmp.write_text(text, encoding="utf-8")
    try:
        outcome = importer.parse(tmp)
        assert outcome.topic == "_tmp_no_meta"
        assert outcome.questions[0].topic == "_tmp_no_meta"
    finally:
        tmp.unlink(missing_ok=True)
