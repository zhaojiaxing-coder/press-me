"""报告聚合：权重、强弱项阈值、失败轮排除与落盘。"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from pressme.bank.models import Question
from pressme.core.config import settings
from pressme.core.db import session_scope
from pressme.core.hashing import content_hash
from pressme.engine.models import Session, SessionState, Turn
from pressme.report import service as report_service
from pressme.report.models import InterviewScore

SCORES_WEAK_DEPTH = {"correctness": 5, "depth": 2, "communication": 4, "authenticity": 4}
SCORES_MIDDLE = {"correctness": 3, "depth": 3, "communication": 3, "authenticity": 3}


def _question(topic: str, title: str) -> int:
    with session_scope() as db:
        body = f"{title} 的边界与取舍。"
        question = Question(
            title=title,
            body=body,
            answer="参考答案",
            topic=topic,
            difficulty="medium",
            source="test",
            tags=topic,
            content_hash=content_hash(title, body),
        )
        db.add(question)
        db.flush()
        return question.id


def _build_session() -> int:
    jvm = _question("JVM", "JVM 内存结构")
    redis = _question("Redis", "Redis 缓存穿透")
    with session_scope() as db:
        session = Session(
            interview_type="technical",
            strategy="skill_first",
            state=SessionState.FINISHED.value,
            finished_reason="max_questions",
        )
        db.add(session)
        db.flush()

        def add_turn(index: int, question_id: int, scores: dict[str, int] | None) -> None:
            failed = scores is None
            turn = Turn(
                session_id=session.id,
                turn_index=index,
                question_id=question_id,
                question_text=f"题目 {index}",
                answer_text="候选人的回答",
                decision="next_question",
                evaluation_failed=failed,
                scores_json=None if scores is None else json.dumps(scores),
                verdict_json=None if scores is None else json.dumps({"feedback": "反馈"}),
                tokens_in=10,
                tokens_out=5,
                tokens_estimated=False,
            )
            db.add(turn)

        for index in (1, 2, 3):
            add_turn(index, jvm, SCORES_WEAK_DEPTH)
        add_turn(4, redis, SCORES_MIDDLE)
        add_turn(5, jvm, None)

        db.flush()
        return session.id


def test_report_aggregation_thresholds_and_persistence(
    temp_db: None, fake_llm  # noqa: ANN001
) -> None:
    session_id = _build_session()
    fake_llm._responses = [
        json.dumps(
            {
                "comments": "综合表现中等，深度需要加强。",
                "suggestions": [{"text": "补强 JVM 原理层", "turn_index": 2}],
            },
            ensure_ascii=False,
        )
    ]

    with tempfile.TemporaryDirectory() as raw:
        monkeypatch_dir = Path(raw)
        original = settings.report_dir
        settings.report_dir = monkeypatch_dir
        try:
            view = report_service.ensure_report(session_id, provider=fake_llm)
            assert view is not None

            dimensions = {item.key: item.mean for item in view.dimensions}
            assert dimensions["correctness"] == pytest.approx(4.5)
            assert dimensions["depth"] == pytest.approx(2.25)
            assert view.total == pytest.approx(3.5625, abs=0.01)

            topics = {item.topic: item for item in view.topics}
            assert topics["JVM"].samples == 3
            assert "深度" in topics["JVM"].weak
            assert "准确性" in topics["JVM"].strong
            assert topics["Redis"].samples == 1
            assert topics["Redis"].insufficient

            assert view.missing_turns == [5]
            assert view.comments == "综合表现中等，深度需要加强。"
            assert view.suggestions[0].turn_index == 2
            assert view.coverage.exhausted is False
            # 失败轮也消耗了 token，一并计入本场用量
            assert view.tokens.input == 50
            assert view.tokens.output == 25

            markdown = (monkeypatch_dir / f"{session_id}.md").read_text(encoding="utf-8")
            assert "# 面试报告" in markdown
            assert "数据缺失" in markdown
        finally:
            settings.report_dir = original

    with session_scope() as db:
        session = db.get(Session, session_id)
        score = db.query(InterviewScore).filter_by(session_id=session_id).first()
        assert session is not None and session.state == "reported"
        assert session.report_md_path
        assert score is not None and score.report_json

    assert report_service.load_report(session_id) is not None
    assert len(report_service.list_reports()) == 1


def test_regenerate_archives_previous_markdown(
    temp_db: None, fake_llm  # noqa: ANN001
) -> None:
    session_id = _build_session()
    fake_llm._responses = [
        json.dumps({"comments": "第一版", "suggestions": []}, ensure_ascii=False),
        json.dumps({"comments": "第二版", "suggestions": []}, ensure_ascii=False),
    ]

    with tempfile.TemporaryDirectory() as raw:
        directory = Path(raw)
        original = settings.report_dir
        settings.report_dir = directory
        try:
            report_service.ensure_report(session_id, provider=fake_llm)
            report_service.ensure_report(session_id, provider=fake_llm, force=True)
            history = directory / "history"
            assert history.is_dir()
            assert list(history.glob(f"{session_id}.*.md"))
        finally:
            settings.report_dir = original
