"""题库服务：导入落库、排除标记、统计与检索入口。

CLI 与 HTTP 都只调本模块，两端口径一致（规格「HTTP 接口」：CLI 与 HTTP 语义等价）。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from pressme import embedding as embedding_module
from pressme.bank import jobs
from pressme.bank.ingest.base import ImporterError, ParseOutcome
from pressme.bank.ingest.feishu_doc import (
    SUPPORTED_DOC_TYPES,
    DocMeta,
    FeishuClient,
    FeishuConfigError,
    to_outcome,
)
from pressme.bank.ingest.local_file import LocalFileImporter
from pressme.bank.ingest.web_url import WebUrlImporter
from pressme.bank.jobs import Job
from pressme.bank.models import EMBEDDING_DIM, Question, SyncState
from pressme.bank.retrieve import pgvector as vector_channel
from pressme.bank.retrieve.hybrid import Candidate, rank
from pressme.core.config import settings
from pressme.core.db import session_scope
from pressme.core.hashing import content_hash
from pressme.embedding import DimensionMismatchError, EmbeddingError, EmbeddingProvider

logger = logging.getLogger(__name__)

# 单批嵌入条数：DashScope 单次上限 10 条，这里按 10 对齐，避免实现层再切一遍
EMBED_BATCH = 10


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
    auto_embed: str = "not_requested"


@dataclass(frozen=True)
class EmbedReport:
    total: int
    embedded: int
    failed: tuple[FailedItem, ...] = field(default_factory=tuple)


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


def _persist(outcome: ParseOutcome, source: str) -> tuple[int, int, tuple[FailedItem, ...]]:
    """按 (content_hash, source) 幂等入库，返回 (added, skipped, 条目级失败)。

    三条导入通道共用：规格「存储形态」要求所有通道产出一致 schema，
    因此落库口径只允许有一份实现。
    """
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

            # 查后插不原子：并发导入同一来源时靠 savepoint 隔离，冲突记为跳过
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

    failures = tuple(FailedItem(where=item.where, reason=item.reason) for item in outcome.failures)
    return added, skipped, failures


def _import_one(path: Path) -> FileImport:
    """单个文件：解析 → 按 (content_hash, source) 幂等入库。文件级失败抛 ImporterError。"""
    outcome = LocalFileImporter().parse(path)
    added, skipped, failed = _persist(outcome, f"local:{path.stem}")

    return FileImport(
        path=str(path),
        added=added,
        skipped=skipped,
        failed=failed,
        topic=outcome.topic,
    )


def _to_ms(stamp: datetime) -> int:
    """UTC 时间 → 毫秒时间戳（入库时按 UTC naive 存）。"""
    return int(stamp.replace(tzinfo=UTC).timestamp() * 1000)


def _from_ms(milliseconds: int) -> datetime:
    return datetime.fromtimestamp(milliseconds / 1000, tz=UTC).replace(tzinfo=None)


def _feishu_client() -> FeishuClient:
    if not settings.feishu_app_id or not settings.feishu_app_secret:
        raise FeishuConfigError(
            "缺少飞书应用凭证：请设置 PRESSME_FEISHU_APP_ID 与 PRESSME_FEISHU_APP_SECRET"
        )
    return FeishuClient(settings.feishu_app_id, settings.feishu_app_secret)


def start_feishu_sync(folder_token: str) -> Job:
    """建任务并投递后台执行（规格：飞书同步走 202 + job）。

    凭证缺失、清单拉取失败在这里同步抛错（HTTP 400），不进后台——
    否则前端拿到 202 却永远等不到结果，也没法区分「权限不足」与「暂无文档」。
    """
    client = _feishu_client()
    docs = client.list_docs(folder_token)

    job = jobs.create("import_feishu", len(docs))
    jobs.submit(run_feishu_sync, job, folder_token, docs, client)
    return job


def run_feishu_sync(
    job: Job, folder_token: str, docs: Sequence[DocMeta], client: FeishuClient
) -> None:
    """同步主循环：按 update_time 增量、逐篇落库、缺失归档。

    单篇失败不阻塞整批（规格「条目级失败」的同一取向）；结束时统一归档
    「本次快照里消失但库里有记录」的文档。
    """
    processed = 0
    try:
        known = _known_docs(folder_token)
        for doc in docs:
            processed += 1
            if doc.type not in SUPPORTED_DOC_TYPES:
                jobs.update(
                    job,
                    processed=processed,
                    failed=(doc.name or doc.token, f"不支持的文档类型：{doc.type or '未知'}"),
                )
                continue

            state = known.get(doc.token)
            if (
                state is not None
                and state.missing_at is None
                and _to_ms(state.last_update_time) >= doc.modified_time
            ):
                jobs.update(job, processed=processed)  # 未变化：不消耗 API 配额
                continue

            try:
                content = client.markdown(doc.token)
                outcome = to_outcome(content, doc_name=doc.name, doc_token=doc.token)
                added, _skipped, failures = _persist(outcome, doc.source)
            except ImporterError as exc:
                jobs.update(job, processed=processed, failed=(doc.name or doc.token, str(exc)))
                continue

            _save_cursor(folder_token, doc)
            _restore_archived(doc.source)
            for item in failures:
                jobs.update(job, failed=(f"{doc.name}:{item.where}", item.reason))
            jobs.update(job, processed=processed)

        archived = _archive_missing(folder_token, {doc.token for doc in docs})
        if archived:
            logger.info("飞书同步：有文档从快照消失，归档 %s 道题", archived)
        jobs.finish(job)
    except Exception as exc:  # noqa: BLE001 - 后台线程必须落成 failed，不能静默
        logger.exception("飞书同步失败")
        jobs.finish(job, error=str(exc))


def _known_docs(folder_token: str) -> dict[str, SyncState]:
    with session_scope() as session:
        rows = session.query(SyncState).filter(SyncState.folder_token == folder_token).all()
        return {row.doc_token: row for row in rows}


def _save_cursor(folder_token: str, doc: DocMeta) -> None:
    now = datetime.now()
    with session_scope() as session:
        state = (
            session.query(SyncState)
            .filter(SyncState.folder_token == folder_token, SyncState.doc_token == doc.token)
            .first()
        )
        if state is None:
            state = SyncState(
                folder_token=folder_token,
                doc_token=doc.token,
                last_update_time=_from_ms(doc.modified_time),
            )
            session.add(state)
        state.doc_title = doc.name
        state.last_update_time = _from_ms(doc.modified_time)
        state.last_synced_at = now
        state.missing_at = None


def _archive_missing(folder_token: str, seen: set[str]) -> int:
    """快照中消失的文档：其 source 下题目置 excluded，记 missing_at（不删数据）。"""
    archived = 0
    now = datetime.now()
    with session_scope() as session:
        rows = (
            session.query(SyncState)
            .filter(SyncState.folder_token == folder_token, SyncState.missing_at.is_(None))
            .all()
        )
        for state in rows:
            if state.doc_token in seen:
                continue
            archived += (
                session.query(Question)
                .filter(
                    Question.source == f"feishu:{state.doc_token}",
                    Question.excluded.is_(False),
                )
                .update(
                    {Question.excluded: True, Question.excluded_by_sync: True},
                    synchronize_session=False,
                )
            )
            state.missing_at = now
    return archived


def _restore_archived(source: str) -> None:
    """文档回归：只撤销同步器自己打的标记，人工排除保持原样。"""
    with session_scope() as session:
        session.query(Question).filter(
            Question.source == source, Question.excluded_by_sync.is_(True)
        ).update(
            {Question.excluded: False, Question.excluded_by_sync: False},
            synchronize_session=False,
        )


def import_url(url: str, *, auto_embed: bool | None = None) -> ImportReport:
    """一次性抓取网页入库（规格「外部 URL 导入」），source 记为 `url:<域名>`。"""
    outcome = WebUrlImporter().parse(url)
    host = urlsplit(url).netloc or url
    added, skipped, failed = _persist(outcome, f"url:{host}")

    report = ImportReport(
        channel="url",
        added=added,
        skipped=skipped,
        failed=failed,
        topic=outcome.topic,
    )
    return _with_auto_embed(report, auto_embed)


def import_path(target: str | Path, *, auto_embed: bool | None = None) -> ImportReport:
    """导入单文件或整个目录（md/xml）。

    文件级失败语义：单文件请求直接抛 ImporterError（HTTP 400）；
    目录批量时该文件记为失败，其余文件继续（各文件独立事务）。

    `auto_embed` 缺省跟随 `PRESSME_AUTO_EMBED`：新题入库后同步嵌入（规格
    「自动嵌入」）。嵌入不可用时仍照常入库，只把 `auto_embed` 标为 `skipped`。
    """
    report = _import_target(target)
    return _with_auto_embed(report, auto_embed)


def _import_target(target: str | Path) -> ImportReport:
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


def _with_auto_embed(report: ImportReport, requested: bool | None) -> ImportReport:
    """导入后自动嵌入。嵌入不可用不改变入库结论，只如实标注 `auto_embed`。"""
    wants = settings.auto_embed if requested is None else requested
    if not wants:
        return replace(report, auto_embed="not_requested")
    try:
        outcome = embed_pending()
    except EmbeddingError as exc:
        # 不因嵌入失败拒绝整批导入（规格：auto_embed 为可选字段）
        logger.warning("自动嵌入跳过：%s", exc)
        return replace(report, auto_embed="skipped")

    if not outcome.failed:
        status = "done"
    elif outcome.embedded:
        status = "partial"
    else:
        status = "skipped"
        logger.warning("自动嵌入全部失败，共 %d 条（首个原因：%s）", len(outcome.failed),
                       outcome.failed[0].reason)
    logger.info("自动嵌入：%s，成功 %s/%s", status, outcome.embedded, outcome.total)
    return replace(report, auto_embed=status)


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


# ---------- 嵌入 ----------


def _embed_text(question: Question) -> str:
    """嵌入文本与 BM25 候选文本同源：两个通道看的是同一段内容，分数才可比。"""
    return "\n".join(
        part for part in (question.title, question.body, question.answer, question.tags) if part
    )


def resolve_provider(provider: EmbeddingProvider | None = None) -> EmbeddingProvider:
    """取供应商并校验维度与列宽一致。不一致时报错并给两条处理路径，不静默截断。"""
    resolved = provider or embedding_module.get_provider()
    if resolved.dimension != EMBEDDING_DIM:
        raise DimensionMismatchError(
            f"{resolved.name} 声明 {resolved.dimension} 维，pgvector 列宽为 {EMBEDDING_DIM} 维。"
            f"两条处理路径：① 换用 {EMBEDDING_DIM} 维模型（默认 text-embedding-v3）；"
            f"② 迁移列宽后全量重嵌：ALTER TABLE questions ALTER COLUMN embedding "
            f'TYPE vector({resolved.dimension})，再 POST /api/bank/embed {{"all": true}}。'
            "库中已有向量未被改动。"
        )
    return resolved


# (已处理条数, 本条失败信息或 None)
ProgressHook = Callable[[int, FailedItem | None], None]


def embed_pending(
    *,
    all: bool = False,
    provider: EmbeddingProvider | None = None,
    on_progress: ProgressHook | None = None,
) -> EmbedReport:
    """增量嵌入（默认只处理 `embedding IS NULL`）；`all=True` 为全量重嵌。

    分批提交：中途中断时已完成的题保留，重跑从缺口继续（幂等）。
    单条失败不阻塞整批，失败条目计入 `failed[]`，该题退化为仅 BM25 可召回。
    """
    resolved = resolve_provider(provider)

    with session_scope() as session:
        query = session.query(Question)
        if not all:
            query = query.filter(Question.embedding.is_(None))
        rows = query.order_by(Question.id).all()

        done = 0
        embedded = 0
        failures: list[FailedItem] = []

        for start in range(0, len(rows), EMBED_BATCH):
            batch = rows[start : start + EMBED_BATCH]
            result = embedding_module.embed_with_retry(
                resolved, [_embed_text(row) for row in batch]
            )
            if result.error is not None:
                logger.warning("嵌入批次降级为逐条重试：%s", result.error)

            for index, (row, vector) in enumerate(
                zip(batch, result.vectors, strict=True)
            ):
                done += 1
                if vector is None:
                    failure = FailedItem(
                        where=f"#{row.id} {row.title}", reason=result.reason_of(index)
                    )
                    failures.append(failure)
                    if on_progress:
                        on_progress(done, failure)
                    continue
                row.embedding = vector
                row.embedded_at = datetime.now()
                embedded += 1
                if on_progress:
                    on_progress(done, None)
            session.commit()  # 分批落库：中断不回滚已完成部分

    return EmbedReport(total=len(rows), embedded=embedded, failed=tuple(failures))


def run_embed_job(job: Job, *, all: bool, provider: EmbeddingProvider) -> None:
    """`POST /api/bank/embed` 的后台执行体：进度写 Job，异常落 `failed` + message。"""

    def on_progress(processed: int, failure: FailedItem | None) -> None:
        jobs.update(
            job,
            processed=processed,
            failed=(failure.where, failure.reason) if failure else None,
        )

    try:
        report = embed_pending(all=all, provider=provider, on_progress=on_progress)
    except EmbeddingError as exc:
        logger.warning("嵌入任务失败：%s", exc)
        jobs.finish(job, error=str(exc))
    except Exception as exc:  # noqa: BLE001 - 后台线程兜底，异常必须落进 JobStatus
        logger.exception("嵌入任务出现未预期错误")
        jobs.finish(job, error=f"未预期错误：{exc}")
    else:
        if report.failed and not report.embedded:
            # 一条都没成 = 任务失败（无 Key、鉴权失败）：不能报 done，否则前端会显示「已完成」
            first = report.failed[0]
            jobs.finish(
                job,
                error=f"全部 {len(report.failed)} 条嵌入失败（{first.where}）：{first.reason}",
            )
            return
        jobs.finish(job)
        logger.info("嵌入任务完成：%s/%s", report.embedded, report.total)


def start_embed_job(*, all: bool = False, provider: EmbeddingProvider | None = None) -> Job:
    """建任务并投递后台执行。

    维度不符、供应商不可用在这里同步抛错（HTTP 400），不进后台——
    否则前端拿到 202 却永远等不到结果。
    """
    resolved = resolve_provider(provider)

    with session_scope() as session:
        query = session.query(func.count(Question.id))
        if not all:
            query = query.filter(Question.embedding.is_(None))
        total = int(query.scalar() or 0)

    job = jobs.create("embed", total)
    jobs.submit(run_embed_job, job, all=all, provider=resolved)
    return job


def search(
    query: str,
    *,
    topic: str | None = None,
    limit: int = 20,
    query_vector: Sequence[float] | None = None,
) -> SearchOutcome:
    """混合检索入口：BM25 + 向量 + RRF + content_hash 去重。

    `query_vector` 未显式给出时，用当前 EmbeddingProvider 嵌入查询词；相同查询
    在短 TTL 内复用成功向量。库中尚无任何向量时不发多余的 API 调用，直接走纯 BM25。
    嵌入失败按规格降级（日志 + notes 双留痕），不向调用方抛错，也不缓存失败。
    """
    notes: list[str] = []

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
        if query_vector is None:
            query_vector, note = _embed_query(session, query)
            if note:
                notes.append(note)
        if query_vector is not None:
            # 走 pgvector：SQL 侧用 <=> 排序，不在 Python 里全表算余弦
            found = vector_channel.score(session, query_vector, limit=50, topic=topic)
            if found:
                vector_scores = found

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

    return SearchOutcome(
        hits=hits, degraded=result.degraded, notes=tuple(notes) + result.notes
    )


def _embed_query(session: Session, query: str) -> tuple[list[float] | None, str | None]:
    """查询词 → 向量。返回 (向量, 降级原因)。库中无向量时不调 API。"""
    has_vectors = (
        session.query(func.count(Question.id)).filter(Question.embedding.isnot(None)).scalar()
        or 0
    )
    if not has_vectors:
        return None, "题库尚无向量（先执行 POST /api/bank/embed），仅 BM25"

    try:
        provider = resolve_provider()
    except EmbeddingError as exc:
        return None, f"查询嵌入失败，仅 BM25：{exc}"

    model = str(getattr(provider, "model", ""))
    cache_key = (provider.name, model, provider.dimension, query)
    cached = embedding_module.query_vectors.get(cache_key)
    if cached is not None:
        return cached, None

    try:
        result = embedding_module.embed_with_retry(provider, [query], per_item=False)
    except EmbeddingError as exc:
        return None, f"查询嵌入失败，仅 BM25：{exc}"

    vector = result.vectors[0]
    if vector is None:  # pragma: no cover - per_item=False 时以异常表达失败
        return None, "查询嵌入无结果，仅 BM25"
    embedding_module.query_vectors.put(cache_key, vector)
    return vector, None


__all__ = [
    "BankStats",
    "EmbedReport",
    "FailedItem",
    "FileImport",
    "ImportReport",
    "SearchHit",
    "SearchOutcome",
    "embed_pending",
    "get_question",
    "import_path",
    "list_questions",
    "resolve_provider",
    "run_embed_job",
    "search",
    "set_excluded",
    "start_embed_job",
    "stats",
]
