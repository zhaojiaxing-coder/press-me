"""pgvector 通道：`<=>` 排序、过滤与相似度口径。"""

from __future__ import annotations

from pressme.db import session_scope
from pressme.models import Question
from pressme.retrieve.pgvector import score, to_literal

BASE = [1.0] + [0.0] * 1023
NEAR = [0.9, 0.1] + [0.0] * 1022
FAR = [0.0, 1.0] + [0.0] * 1022


def _seed() -> dict[str, int]:
    with session_scope() as session:
        rows = {
            "base": Question(
                title="基线", body="b", topic="JVM", source="local:t",
                tags="", content_hash="h-base", embedding=BASE,
            ),
            "near": Question(
                title="近似", body="b", topic="JVM", source="local:t",
                tags="", content_hash="h-near", embedding=NEAR,
            ),
            "far": Question(
                title="远离", body="b", topic="Redis", source="local:t",
                tags="", content_hash="h-far", embedding=FAR,
            ),
        }
        for question in rows.values():
            session.add(question)
        session.flush()
        return {key: question.id for key, question in rows.items()}


def test_literal_format() -> None:
    assert to_literal([1.0, 0.5]) == "[1.000000,0.500000]"


def test_orders_by_cosine_similarity(temp_db: None) -> None:
    ids = _seed()
    with session_scope() as session:
        scores = score(session, BASE, limit=3)

    ordered = list(scores)
    assert ordered == [ids["base"], ids["near"], ids["far"]]
    assert scores[ids["base"]] > scores[ids["near"]] > scores[ids["far"]]


def test_filters_topic_and_excluded(temp_db: None) -> None:
    ids = _seed()
    with session_scope() as session:
        only_jvm = score(session, BASE, limit=10, topic="JVM")
        assert set(only_jvm) == {ids["base"], ids["near"]}

        session.get(Question, ids["base"]).excluded = True
        session.flush()
        after_exclude = score(session, BASE, limit=10)
        assert ids["base"] not in after_exclude


def test_skips_rows_without_embedding(temp_db: None) -> None:
    with session_scope() as session:
        session.add(
            Question(
                title="未嵌入", body="b", topic="JVM", source="local:t",
                tags="", content_hash="h-none",
            )
        )
    with session_scope() as session:
        assert score(session, BASE, limit=10) == {}
