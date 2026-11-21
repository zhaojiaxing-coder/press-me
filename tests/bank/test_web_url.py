"""外部 URL 导入：正文切题、robots 拦截、超时、礼貌延迟与 source 口径。

全部离线：httpx.MockTransport 冒充目标站点，注入 sleep 记录等待量，
不触网、不 sleep，单用例 <1s（规格「测试纪律」）。
"""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient

from pressme.api.main import app
from pressme.bank.ingest.base import ImporterError, ParseOutcome
from pressme.bank.ingest.web_url import WebUrlImporter, _Throttle, html_to_markdown
from pressme.bank.models import Question
from pressme.core.db import session_scope

PAGE = """
<html><head><title>JVM 专题</title></head>
<body>
<nav>首页 / 题库</nav>
<script>var a = "不该入题";</script>
<style>.x{color:red}</style>
<h1>JVM</h1>
<h2>1. 什么是逃逸分析</h2>
<p>解释对象分配位置的判定依据。</p>
<p>答案：若对象不会逃出方法，可栈上分配。</p>
<h2>2. 类加载的双亲委派</h2>
<p>描述委派顺序。</p>
<footer>版权所有</footer>
</body></html>
"""

Handler = Callable[[httpx.Request], httpx.Response]


def _importer(handler: Handler, *, delay: float = 0.0) -> WebUrlImporter:
    transport = httpx.MockTransport(handler)
    return WebUrlImporter(
        throttle=_Throttle(delay=delay, clock=lambda: 0.0, sleep=lambda _: None),
        client_factory=lambda: httpx.Client(transport=transport),
    )


def _site(requests: list[str], *, robots: str = "User-agent: *\nAllow: /\n") -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        return httpx.Response(200, text=PAGE, headers={"content-type": "text/html"})

    return handler


def _all_text(outcome: ParseOutcome) -> str:
    return "\n".join(f"{q.title}\n{q.body}\n{q.answer or ''}" for q in outcome.questions)


def _mock_default_client(monkeypatch: pytest.MonkeyPatch, handler: Handler) -> None:
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        WebUrlImporter, "_default_client", lambda self: httpx.Client(transport=transport)
    )


# ---------- 正文 → 题目 ----------


def test_html_headings_become_question_boundaries() -> None:
    outcome = _importer(_site([])).parse("https://example.com/jvm")

    assert [q.title for q in outcome.questions] == ["1. 什么是逃逸分析", "2. 类加载的双亲委派"]
    assert outcome.topic == "JVM"  # h1 作专题
    assert outcome.questions[0].answer == "若对象不会逃出方法，可栈上分配。"
    # 站点骨架（导航、页脚）不是题目内容
    text = _all_text(outcome)
    assert "首页" not in text
    assert "版权所有" not in text


def test_script_and_style_text_never_leaks_into_questions() -> None:
    markdown = html_to_markdown(PAGE, fallback_title="x")

    assert "不该入题" not in markdown
    assert "color:red" not in markdown


# ---------- 抓取前置条件 ----------


def test_robots_disallow_fails_without_fetching_page() -> None:
    requests: list[str] = []
    importer = _importer(_site(requests, robots="User-agent: *\nDisallow: /jvm\n"))

    with pytest.raises(ImporterError, match="robots.txt 禁止抓取"):
        importer.parse("https://example.com/jvm")

    assert requests == ["/robots.txt"]  # 正文一次都没请求


def test_robots_unreachable_does_not_block_import() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text=PAGE, headers={"content-type": "text/html"})

    assert len(_importer(handler).parse("https://example.com/jvm").questions) == 2


def test_timeout_reports_reason() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(ImporterError, match="抓取超时"):
        _importer(handler).parse("https://slow.example.com/q")


def test_non_http_scheme_is_rejected() -> None:
    # 安全边界：禁止 file:// 等本地方案，否则等于开一个任意文件读取入口
    with pytest.raises(ImporterError, match="仅支持 http/https"):
        _importer(_site([])).parse("file:///etc/passwd")


def test_page_without_question_headings_fails() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(
            200,
            text="<html><body><p>空空如也</p></body></html>",
            headers={"content-type": "text/html"},
        )

    with pytest.raises(ImporterError, match="未切分出任何题目"):
        _importer(handler).parse("https://example.com/empty")


# ---------- 礼貌延迟 ----------


def test_polite_delay_applies_to_second_request_on_same_host() -> None:
    waits: list[float] = []
    clock = iter([100.0, 100.5])
    throttle = _Throttle(delay=2.0, clock=lambda: next(clock), sleep=waits.append)

    assert throttle.wait("example.com") == 0.0  # 首次不等待
    assert throttle.wait("example.com") == pytest.approx(1.5)  # 距上次只过了 0.5s
    assert waits == [pytest.approx(1.5)]


# ---------- HTTP 端到端 ----------


def test_url_import_persists_with_domain_as_source(
    temp_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mock_default_client(monkeypatch, _site([]))
    client = TestClient(app)

    resp = client.post(
        "/api/bank/import",
        json={"channel": "url", "target": "https://example.com/jvm", "auto_embed": False},
    )

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["channel"] == "url"
    assert payload["added"] == 2
    assert payload["auto_embed"] == "not_requested"

    with session_scope() as session:
        sources = {row.source for row in session.query(Question)}
    assert sources == {"url:example.com"}


def test_url_import_failure_is_400_and_writes_nothing(
    temp_db: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        return httpx.Response(200, text=PAGE, headers={"content-type": "text/html"})

    _mock_default_client(monkeypatch, handler)
    client = TestClient(app)

    resp = client.post(
        "/api/bank/import", json={"channel": "url", "target": "https://example.com/jvm"}
    )

    assert resp.status_code == 400
    assert "robots.txt" in resp.json()["detail"]
    assert client.get("/api/bank/stats").json()["total"] == 0
