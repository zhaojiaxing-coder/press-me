"""题库服务：幂等导入、两层失败、排除标记、检索降级。"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest

from pressme.bank import service as bank
from pressme.bank.ingest.base import ImporterError

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
JVM = FIXTURES / "jvm.md"
REDIS = FIXTURES / "redis.xml"

# 向量列是 vector(1024)：测试用同一维度的单位向量，避免维度不匹配
UNIT = [1.0] + [0.0] * 1023


def test_import_is_idempotent_by_content_hash(temp_db: None) -> None:
    first = bank.import_path(JVM)
    assert (first.added, first.skipped) == (3, 0)
    assert first.topic == "JVM"

    second = bank.import_path(JVM)
    assert (second.added, second.skipped) == (0, 3)


def test_item_level_failure_keeps_successes(temp_db: None) -> None:
    report = bank.import_path(REDIS)

    assert report.added == 2
    assert len(report.failed) == 1
    assert "缺少 title" in report.failed[0].reason
    assert bank.stats().total == 2


def test_stats_group_by_topic(temp_db: None) -> None:
    bank.import_path(JVM)
    bank.import_path(REDIS)
    data = bank.stats()

    assert data.total == 5
    assert dict(data.by_topic) == {"JVM": 3, "Redis": 2}
    assert data.embedded == 0
    assert data.excluded == 0


def test_exclude_by_source_removes_from_search_and_include_restores(temp_db: None) -> None:
    bank.import_path(JVM)
    assert bank.search("JVM 运行时数据区").hits

    assert bank.set_excluded(source="local:jvm", excluded=True) == 3
    assert bank.search("JVM 运行时数据区").hits == ()

    assert bank.set_excluded(source="local:jvm", excluded=False) == 3
    assert bank.search("JVM 运行时数据区").hits


def test_exclude_requires_a_selector(temp_db: None) -> None:
    with pytest.raises(ValueError, match="ids 或 source"):
        bank.set_excluded()


def test_search_degrades_to_bm25_without_embeddings(temp_db: None) -> None:
    bank.import_path(JVM)
    outcome = bank.search("GC 可达性")

    assert outcome.degraded is True
    assert outcome.notes
    assert outcome.hits[0].question.title.startswith("GC")
    assert outcome.hits[0].channels == ("bm25",)


def test_list_questions_can_include_or_hide_excluded(temp_db: None) -> None:
    bank.import_path(JVM)
    target = bank.list_questions(limit=1)[0]
    bank.set_excluded(ids=[target.id], excluded=True)

    assert len(bank.list_questions()) == 3
    assert len(bank.list_questions(include_excluded=False)) == 2


def test_import_directory_recurses_and_survives_file_level_failure(temp_db: None) -> None:
    """目录批量：坏文件只记失败，不影响其余文件（各文件独立事务）。"""
    with tempfile.TemporaryDirectory() as raw:
        root = Path(raw)
        (root / "nested").mkdir()
        shutil.copy(JVM, root / "jvm.md")
        (root / "nested" / "broken.md").write_text("没有标题的正文\n", encoding="utf-8")

        report = bank.import_path(root)

    assert report.added == 3
    assert len(report.files) == 2
    assert len(report.failed) == 1
    assert "未切分出任何题目" in report.failed[0].reason


def test_single_file_level_failure_still_raises(temp_db: None) -> None:
    """单文件请求不静默降级为「部分成功」：解析失败必须抛，让 HTTP 返回 400。"""
    with pytest.raises(ImporterError, match="未切分出任何题目"):
        bank.import_path(FIXTURES / "empty.md")


def test_search_uses_vector_channel_when_query_vector_given(temp_db: None) -> None:
    """提供 query_vector 且库中已有嵌入时，必须双通道融合，不再标记降级。"""
    from datetime import datetime

    from pressme.bank.models import Question
    from pressme.core.db import session_scope

    bank.import_path(JVM)
    with session_scope() as session:
        for question in session.query(Question):
            question.embedding = UNIT
            question.embedded_at = datetime.now()

    outcome = bank.search("JVM", query_vector=UNIT, limit=5)

    assert outcome.degraded is False
    assert outcome.hits
    assert "vector" in outcome.hits[0].channels


def test_search_embeds_query_when_provider_available(temp_db: None, monkeypatch) -> None:  # noqa: ANN001
    """调用方不给查询向量时，用当前 provider 现场嵌入——向量通道默认就通。"""
    from datetime import datetime

    from pressme import embedding
    from pressme.bank.models import Question
    from pressme.core.config import settings
    from pressme.core.db import session_scope

    monkeypatch.setattr(settings, "embedding_provider", "mock")
    embedding.reset_providers()

    bank.import_path(JVM)
    with session_scope() as session:
        for question in session.query(Question):
            question.embedding = UNIT
            question.embedded_at = datetime.now()

    outcome = bank.search("JVM", limit=5)

    assert outcome.degraded is False
    assert "vector" in outcome.hits[0].channels


def test_search_degrades_with_reason_when_provider_unavailable(
    temp_db: None, monkeypatch
) -> None:  # noqa: ANN001
    """provider 不可用（无 Key）时降级为纯 BM25，并把原因写进 notes。"""
    from datetime import datetime

    from pressme import embedding
    from pressme.bank.models import Question
    from pressme.core.config import settings
    from pressme.core.db import session_scope

    monkeypatch.setattr(settings, "embedding_provider", "dashscope")
    monkeypatch.setattr(settings, "dashscope_api_key", "")
    embedding.reset_providers()

    bank.import_path(JVM)
    with session_scope() as session:
        for question in session.query(Question):
            question.embedding = UNIT
            question.embedded_at = datetime.now()

    outcome = bank.search("JVM", limit=5)

    assert outcome.degraded is True
    assert outcome.hits[0].channels == ("bm25",)
    assert any("查询嵌入失败" in note for note in outcome.notes)
