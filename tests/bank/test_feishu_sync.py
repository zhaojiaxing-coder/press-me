"""飞书文件夹同步：首次全量、增量游标、缺失归档与恢复、凭证与错误语义。

全部离线：httpx.MockTransport 冒充飞书开放平台，请求路径与字段名以
`lark-oapi 1.8.0` 的响应模型为准（见 feishu_doc 模块 docstring）。
"""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient

from pressme.api.main import app
from pressme.bank import jobs, service
from pressme.bank.ingest.feishu_doc import (
    DocMeta,
    FeishuClient,
    blocks_to_markdown,
    to_outcome,
)
from pressme.bank.models import Question, SyncState
from pressme.core.config import settings
from pressme.core.db import session_scope

FOLDER = "fldcnTEST"

Handler = Callable[[httpx.Request], httpx.Response]


# ---------- 构造飞书侧数据 ----------


def _heading(block_id: str, text: str, level: int, children: list[str] | None = None) -> dict:
    return {
        "block_id": block_id,
        "block_type": 2 + level,
        f"heading{level}": {"elements": [{"text_run": {"content": text}}]},
        "children": children or [],
    }


def _text(block_id: str, text: str) -> dict:
    return {
        "block_id": block_id,
        "block_type": 2,
        "text": {"elements": [{"text_run": {"content": text}}]},
    }


def _page(block_id: str, title: str, children: list[str]) -> dict:
    return {
        "block_id": block_id,
        "block_type": 1,
        "page": {"elements": [{"text_run": {"content": title}}]},
        "children": children,
    }


def _doc_blocks() -> list[dict]:
    """飞书返回的是扁平块集合，顺序不保证。这里故意打乱，只有按 children
    递归才能还原阅读顺序——顺序敏感的 bug 才会被这条样本抓到。"""
    return [
        _heading("h2a", "2. 什么是逃逸分析", 2),
        _text("a2a", "答案：不会逃出方法时可栈上分配。"),
        _page("doc1", "JVM 专题", ["h1", "h2a", "p2a", "a2a", "h2b"]),
        _text("p2a", "解释对象分配位置的判定依据。"),
        _heading("h1", "JVM", 1),
        _heading("h2b", "3. 双亲委派", 2),
    ]


def _site(
    requests: list[tuple[str, str]],
    *,
    files: list[dict],
    blocks: dict[str, list[dict]],
    api_code: dict[str, int] | None = None,
) -> Handler:
    api_code = api_code or {}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        requests.append((request.method, path))
        if path.endswith("/tenant_access_token/internal"):
            return httpx.Response(
                200, json={"code": 0, "tenant_access_token": "t-test", "expire": 7200}
            )
        if path.endswith("/drive/v1/files"):
            if api_code.get("files"):
                return httpx.Response(200, json={"code": api_code["files"], "msg": "无权限"})
            return httpx.Response(
                200, json={"code": 0, "data": {"files": files, "has_more": False}}
            )
        for token in blocks:
            if path.endswith(f"/documents/{token}/blocks"):
                if api_code.get(token):
                    return httpx.Response(200, json={"code": api_code[token], "msg": "文档不可读"})
                return httpx.Response(
                    200, json={"code": 0, "data": {"items": blocks[token], "has_more": False}}
                )
        return httpx.Response(404, json={"code": 404, "msg": "not found"})

    return handler


def _use_site(monkeypatch: pytest.MonkeyPatch, handler: Handler) -> None:
    monkeypatch.setattr(settings, "feishu_app_id", "cli_test")
    monkeypatch.setattr(settings, "feishu_app_secret", "secret_test")
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        FeishuClient, "_default_client", lambda self: httpx.Client(transport=transport)
    )


def _meta(token: str, name: str, modified: int, *, type_: str = "docx") -> DocMeta:
    return DocMeta(token=token, name=name, type=type_, modified_time=modified)


def _run(docs: list[DocMeta]) -> jobs.Job:
    job = jobs.create("import_feishu", len(docs))
    client = service._feishu_client()
    service.run_feishu_sync(job, FOLDER, docs, client)
    return job


def _questions(source: str | None = None) -> list[Question]:
    with session_scope() as session:
        query = session.query(Question)
        if source:
            query = query.filter(Question.source == source)
        return list(query.order_by(Question.id))


# ---------- 纯函数：块 → markdown ----------


def test_blocks_to_markdown_keeps_heading_levels_and_children_order() -> None:
    markdown = blocks_to_markdown(_doc_blocks())

    assert markdown.splitlines()[:2] == ["# JVM 专题", "# JVM"]
    # 题面与答案必须各自成行、顺序不乱
    outcome = to_outcome(markdown, doc_name="JVM 专题", doc_token="doc1")
    assert [q.title for q in outcome.questions] == ["2. 什么是逃逸分析", "3. 双亲委派"]
    assert outcome.questions[0].answer == "不会逃出方法时可栈上分配。"


# ---------- 首次全量 ----------


def test_first_sync_persists_docs_and_records_cursor(
    temp_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests: list[tuple[str, str]] = []
    _use_site(
        monkeypatch,
        _site(
            requests,
            files=[{"token": "doc1", "name": "JVM 专题", "type": "docx", "modified_time": 1000}],
            blocks={"doc1": _doc_blocks()},
        ),
    )

    job = _run([_meta("doc1", "JVM 专题", 1000)])

    assert job.state == "done"
    assert job.processed == 1
    assert job.failed == []
    questions = _questions()
    assert len(questions) == 2
    assert {q.source for q in questions} == {"feishu:doc1"}

    with session_scope() as session:
        state = session.query(SyncState).one()
    assert state.folder_token == FOLDER
    assert state.doc_token == "doc1"
    assert state.missing_at is None


# ---------- 增量 ----------


def test_incremental_sync_skips_unchanged_docs(
    temp_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests: list[tuple[str, str]] = []
    _use_site(
        monkeypatch,
        _site(
            requests,
            files=[
                {"token": "doc1", "name": "A", "type": "docx", "modified_time": 1000},
                {"token": "doc2", "name": "B", "type": "docx", "modified_time": 1000},
            ],
            blocks={"doc1": _doc_blocks(), "doc2": _doc_blocks()},
        ),
    )
    _run([_meta("doc1", "A", 1000), _meta("doc2", "B", 1000)])
    requests.clear()

    # 只有 doc2 在飞书侧被编辑：doc1 必须一次都不拉
    _run([_meta("doc1", "A", 1000), _meta("doc2", "B", 2000)])

    pulled = [path for _, path in requests if path.endswith("/blocks")]
    assert len(pulled) == 1 and "doc2" in pulled[0]


def test_pagination_follows_next_page_token(
    temp_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/tenant_access_token/internal"):
            return httpx.Response(200, json={"code": 0, "tenant_access_token": "t"})
        if path.endswith("/drive/v1/files"):
            if request.url.params.get("page_token") == "p2":
                return httpx.Response(
                    200,
                    json={
                        "code": 0,
                        "data": {
                            "files": [
                                {"token": "doc2", "name": "B", "type": "docx", "modified_time": 1}
                            ],
                            "has_more": False,
                        },
                    },
                )
            return httpx.Response(
                200,
                json={
                    "code": 0,
                    "data": {
                        "files": [
                            {"token": "doc1", "name": "A", "type": "docx", "modified_time": 1}
                        ],
                        "has_more": True,
                        "next_page_token": "p2",
                    },
                },
            )
        return httpx.Response(404)

    _use_site(monkeypatch, handler)
    client = service._feishu_client()

    docs = client.list_docs(FOLDER)

    assert [doc.token for doc in docs] == ["doc1", "doc2"]


# ---------- 缺失归档与恢复 ----------


def test_deleted_doc_archives_then_restore_revives(
    temp_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_site(
        monkeypatch,
        _site(
            [],
            files=[{"token": "doc1", "name": "A", "type": "docx", "modified_time": 1000}],
            blocks={"doc1": _doc_blocks()},
        ),
    )
    _run([_meta("doc1", "A", 1000)])
    assert all(not q.excluded for q in _questions())

    # 飞书侧删除：快照里没有 doc1 → 该 source 下题目全部 excluded，数据保留
    _run([])
    archived = _questions("feishu:doc1")
    assert archived and all(q.excluded and q.excluded_by_sync for q in archived)
    with session_scope() as session:
        assert session.query(SyncState).one().missing_at is not None

    # 文档回归 → 撤销同步器打的标记
    _run([_meta("doc1", "A", 3000)])
    assert all(not q.excluded and not q.excluded_by_sync for q in _questions("feishu:doc1"))


def test_manual_exclusion_survives_restore(
    temp_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_site(
        monkeypatch,
        _site(
            [],
            files=[{"token": "doc1", "name": "A", "type": "docx", "modified_time": 1000}],
            blocks={"doc1": _doc_blocks()},
        ),
    )
    _run([_meta("doc1", "A", 1000)])

    # 用户手动排除其中一题（HR 面之类），不是同步器打的标记
    with session_scope() as session:
        target = session.query(Question).order_by(Question.id).first()
        assert target is not None
        target.excluded = True
    _run([])  # 文档消失
    _run([_meta("doc1", "A", 5000)])  # 文档回归

    with session_scope() as session:
        rows = {q.title: q.excluded for q in session.query(Question)}
    assert rows["2. 什么是逃逸分析"] is True  # 人工排除不被顺手改回来
    assert rows["3. 双亲委派"] is False


# ---------- 凭证与错误语义 ----------


def test_missing_credentials_is_400_before_job() -> None:
    client = TestClient(app)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(settings, "feishu_app_id", "")
        patch.setattr(settings, "feishu_app_secret", "")
        resp = client.post("/api/bank/import", json={"channel": "feishu", "target": FOLDER})

    assert resp.status_code == 400
    assert "PRESSME_FEISHU_APP_ID" in resp.json()["detail"]


def test_import_returns_202_with_job(temp_db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    _use_site(
        monkeypatch,
        _site(
            [],
            files=[
                {"token": "doc1", "name": "A", "type": "docx", "modified_time": 1},
                {"token": "doc2", "name": "B", "type": "docx", "modified_time": 1},
            ],
            blocks={"doc1": _doc_blocks(), "doc2": _doc_blocks()},
        ),
    )
    # 只验证受理形状与参数传递，后台执行由上面的同步用例覆盖
    monkeypatch.setattr(service, "run_feishu_sync", lambda *a, **k: None)
    client = TestClient(app)

    resp = client.post("/api/bank/import", json={"channel": "feishu", "target": FOLDER})

    assert resp.status_code == 202
    assert resp.json()["total"] == 2
    job = jobs.get(resp.json()["job_id"])
    assert job is not None and job.kind == "import_feishu"


def test_single_doc_failure_does_not_block_batch(
    temp_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests: list[tuple[str, str]] = []
    _use_site(
        monkeypatch,
        _site(
            requests,
            files=[],
            blocks={"doc1": _doc_blocks(), "doc2": _doc_blocks()},
            api_code={"doc1": 1770032},  # 该文档无权限
        ),
    )

    job = _run([_meta("doc1", "A", 1000), _meta("doc2", "B", 1000)])

    assert job.state == "done"
    assert [where for where, _ in job.failed] == ["A"]
    assert "1770032" in job.failed[0][1]
    assert {q.source for q in _questions()} == {"feishu:doc2"}  # 另一篇照常入库


def test_non_docx_entries_are_reported_not_silently_dropped(
    temp_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _use_site(
        monkeypatch,
        _site([], files=[], blocks={}),
    )

    job = _run([_meta("sht1", "表格", 1, type_="sheet")])

    assert job.state == "done"
    assert job.failed and "不支持的文档类型" in job.failed[0][1]
