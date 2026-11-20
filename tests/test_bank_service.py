"""题库服务：幂等导入、两层失败、排除标记、检索降级。"""

from __future__ import annotations

from pathlib import Path

import pytest

from pressme import bank

FIXTURES = Path(__file__).parent / "fixtures"
JVM = FIXTURES / "jvm.md"
REDIS = FIXTURES / "redis.xml"


def test_import_is_idempotent_by_content_hash(temp_db: None) -> None:
    first = bank.import_file(JVM)
    assert (first.added, first.skipped) == (3, 0)
    assert first.topic == "JVM"

    second = bank.import_file(JVM)
    assert (second.added, second.skipped) == (0, 3)


def test_item_level_failure_keeps_successes(temp_db: None) -> None:
    report = bank.import_file(REDIS)

    assert report.added == 2
    assert len(report.failed) == 1
    assert "缺少 title" in report.failed[0].reason
    assert bank.stats().total == 2


def test_stats_group_by_topic(temp_db: None) -> None:
    bank.import_file(JVM)
    bank.import_file(REDIS)
    data = bank.stats()

    assert data.total == 5
    assert dict(data.by_topic) == {"JVM": 3, "Redis": 2}
    assert data.embedded == 0
    assert data.excluded == 0


def test_exclude_by_source_removes_from_search_and_include_restores(temp_db: None) -> None:
    bank.import_file(JVM)
    assert bank.search("JVM 运行时数据区").hits

    assert bank.set_excluded(source="local:jvm", excluded=True) == 3
    assert bank.search("JVM 运行时数据区").hits == ()

    assert bank.set_excluded(source="local:jvm", excluded=False) == 3
    assert bank.search("JVM 运行时数据区").hits


def test_exclude_requires_a_selector(temp_db: None) -> None:
    with pytest.raises(ValueError, match="ids 或 source"):
        bank.set_excluded()


def test_search_degrades_to_bm25_without_embeddings(temp_db: None) -> None:
    bank.import_file(JVM)
    outcome = bank.search("GC 可达性")

    assert outcome.degraded is True
    assert outcome.notes
    assert outcome.hits[0].question.title.startswith("GC")
    assert outcome.hits[0].channels == ("bm25",)


def test_list_questions_can_include_or_hide_excluded(temp_db: None) -> None:
    bank.import_file(JVM)
    target = bank.list_questions(limit=1)[0]
    bank.set_excluded(ids=[target.id], excluded=True)

    assert len(bank.list_questions()) == 3
    assert len(bank.list_questions(include_excluded=False)) == 2
