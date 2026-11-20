"""题库服务：导入落库、排除标记、统计与检索入口。

CLI 与 HTTP 都只调本模块，两端口径一致（规格「HTTP 接口」：CLI 与 HTTP 语义等价）。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.sql.elements import ColumnElement

from pressme.db import session_scope
from pressme.hashing import content_hash
from pressme.ingest.base import ImporterError
from pressme.ingest.local_file import LocalFileImporter
from pressme.models import Question
from pressme.retrieve import vector as vector_channel
from pressme.retrieve.hybrid import Candidate, rank

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FailedItem:
    where: str
    reason: str


@dataclass(frozen=True)
class FileImport:
    path: str
    added: int
    skipped: int
    failed: tuple[FailedItem, ...] = field(default_factory=tuple)
    topic: str | None = None


@dataclass(frozen=True)
class ImportReport:
    channel: str
    added: int
    skipped: int
    failed: tuple[FailedItem, ...] = field(default_factory=tuple)
    files: tuple[FileImport, ...] = field(default_factory=tuple)
    topic: str | None = None


@dataclass(frozen=True)
class BankStats:
    total: int
    embedded: int
    excluded: int
    by_topic: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class SearchHit:
    question: Question
    score: float
    channels: tuple[str, ...]
    sources: tuple[str, ...]


@dataclass(frozen=True)
class SearchOutcome:
    hits: tuple[SearchHit, ...]
    degraded: bool
    notes: tuple[str, ...] = field(default_factory=tuple)


SUPPORTED_SUFFIXES = frozenset({".md", ".markdown", ".xml"})


def _import_one(path: Path) -> FileImport:
    """单个文件：解析 → 按 (content_hash, source) 幂等入库。文件级失败抛 ImporterError。"""
    outcome = LocalFileImporter().parse(path)
    source = f"local:{path.stem}"

    added = skipped = 0
    with session_scope() as session:
        for item in outcome.questions:
            digest = content_hash(item.title, item.body)
            exists = (
                session.query(Question.id)
                .filter(Question.content_hash == digest, Question.source == source)
                .first()
            )
            if exists:
                skipped += 1
                continue

            # 查后插不原子：并发导入同一文件时靠 savepoint 隔离，冲突记为跳过
            try:
                with session.begin_nested():
                    session.add(
                        Question(
                            title=item.title,
                            body=item.body,
                            answer=item.answer,
                            topic=item.topic or outcome.topic,
                            difficulty=item.difficulty,
                            source=source,
                            tags=",".join(item.tags),
                            content_hash=digest,
                        )
                    )
            except IntegrityError:
                logger.info("导入冲突，按已存在处理：%s / %s", source, item.title)
                skipped += 1
                continue
            added += 1

    return FileImport(
        path=str(path),
        added=added,
        skipped=skipped,
        failed=tuple(FailedItem(where=item.where, reason=item.reason) for item in outcome.failures),
        topic=outcome.topic,
    )


def import_path(target: str | Path) -> ImportReport:
    """导入单文件或整个目录（md/xml）。

    文件级失败语义：单文件请求直接抛 ImporterError（HTTP 400）；
    目录批量时该文件记为失败，其余文件继续（各文件独立事务）。
    """
    path = Path(target).expanduser()

    if path.is_file():
        result = _import_one(path)
        return ImportReport(
            channel="file",
            added=result.added,
            skipped=result.skipped,
            failed=result.failed,
            files=(result,),
            topic=result.topic,
        )

    if not path.is_dir():
        raise ImporterError(f"路径不存在：{path}")

    candidates = sorted(
        item
        for item in path.rglob("*")
        if item.is_file() and item.suffix.lower() in SUPPORTED_SUFFIXES
    )
    if not candidates:
        raise ImporterError(f"目录下没有可导入的 md/xml：{path}")

    results: list[FileImport] = []
    for item in candidates:
        try:
            results.append(_import_one(item))
        except ImporterError as exc:
            results.append(
                FileImport(
                    path=str(item),
                    added=0,
                    skipped=0,
                    failed=(FailedItem(where=str(item), reason=str(exc)),),
                )
            )

    return ImportReport(
        channel="file",
        added=sum(item.added for item in results),
        skipped=sum(item.skipped for item in results),
        failed=tuple(failure for item in results for failure in item.failed),
        files=tuple(results),
    )


def stats() -> BankStats:
    with session_scope() as session:
        total = session.query(func.count(Question.id)).scalar() or 0
        embedded = (
            session.query(func.count(Question.id))
            .filter(Question.embedding.isnot(None))
            .scalar()
            or 0
        )
        excluded = (
            session.query(func.count(Question.id)).filter(Question.excluded.is_(True)).scalar() or 0
        )
        rows = (
            session.query(Question.topic, func.count(Question.id))
            .group_by(Question.topic)
            .order_by(func.count(Question.id).desc())
            .all()
        )
        by_topic = tuple((str(topic), int(count)) for topic, count in rows)

    return BankStats(total=total, embedded=embedded, excluded=excluded, by_topic=by_topic)


def set_excluded(
    *,
    ids: Sequence[int] | None = None,
    source: str | None = None,
    excluded: bool = True,
) -> int:
    """按 id 或来源批量打/撤销排除标记。两者都不给视为用法错误。"""
    if not ids and not source:
        raise ValueError("必须指定 ids 或 source 之一")

    with session_scope() as session:
        query = session.query(Question)
        if ids:
            query = query.filter(Question.id.in_(list(ids)))
        if source:
            query = query.filter(Question.source == source)
        affected = query.update({Question.excluded: excluded}, synchronize_session=False)

    return int(affected)


def list_questions(
    *,
    topic: str | None = None,
    q: str | None = None,
    limit: int = 20,
    include_excluded: bool = True,
) -> list[Question]:
    """题库浏览入口（管理用，默认含已排除题，前端以标签区分）。"""
    with session_scope() as session:
        query = session.query(Question)
        if topic:
            query = query.filter(Question.topic == topic)
        if q:
            like = f"%{q}%"
            query = query.filter(Question.title.like(like) | Question.body.like(like))
        if not include_excluded:
            query = query.filter(Question.excluded.is_(False))
        return list(query.order_by(Question.id.desc()).limit(max(1, min(limit, 200))).all())


def get_question(question_id: int) -> Question | None:
    with session_scope() as session:
        return session.get(Question, question_id)


def search(
    query: str,
    *,
    topic: str | None = None,
    limit: int = 20,
    query_vector: Sequence[float] | None = None,
) -> SearchOutcome:
    """混合检索入口：BM25 + 向量 + RRF + content_hash 去重。

    `query_vector` 由调用方（将来的引擎/画像信号）提供；未提供或库中无向量时
    按规格降级为纯 BM25，并在日志与 notes 双留痕。
    """
    with session_scope() as session:
        filters: list[ColumnElement[bool]] = [Question.excluded.is_(False)]
        if topic:
            filters.append(Question.topic == topic)
        rows = session.query(Question).filter(*filters).all()

        candidates = [
            Candidate(
                id=row.id,
                content_hash=row.content_hash,
                source=row.source,
                text="\n".join(
                    part for part in (row.title, row.body, row.answer, row.tags) if part
                ),
            )
            for row in rows
        ]
        by_id = {row.id: row for row in rows}

        vector_scores: dict[int, float] | None = None
        if query_vector is not None:
            vector_hits = vector_channel.search(
                ((row.id, row.embedding) for row in rows), query_vector, limit=50
            )
            if vector_hits:
                vector_scores = {hit.id: hit.score for hit in vector_hits}

        result = rank(candidates, query, vector_scores=vector_scores, limit=limit)

        hits = tuple(
            SearchHit(
                question=by_id[hit.id],
                score=hit.score,
                channels=hit.channels,
                sources=hit.sources,
            )
            for hit in result.hits
            if hit.id in by_id
        )

    if result.degraded:
        # 降级双留痕：日志供事后排查，notes 供调用方即时判断
        logger.warning(
            "检索降级为纯 BM25：%s（候选 %d 条）", result.degraded_reason, len(candidates)
        )

    return SearchOutcome(hits=hits, degraded=result.degraded, notes=result.notes)


__all__ = [
    "BankStats",
    "FailedItem",
    "FileImport",
    "ImportReport",
    "SearchHit",
    "SearchOutcome",
    "get_question",
    "import_path",
    "list_questions",
    "search",
    "set_excluded",
    "stats",
]
