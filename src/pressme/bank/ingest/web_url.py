"""外部 URL 一次性导入（规格 question-bank「外部 URL 导入」）。

四条硬约束：
- 一次性：抓完即弃，不留定时访问（无后台任务、无缓存游标）；
- robots.txt：先取目标站 robots，`Disallow` 命中直接失败，不抓正文；
- 礼貌延迟：同域**内容**请求间隔 ≥ 2s（robots 属协议性请求，不计入）；
  单页导入只发一次内容请求，自然零等待；将来抓分页时由 `_Throttle` 兜住；
- 超时：默认 15s（`PRESSME_URL_FETCH_TIMEOUT_SECONDS`），超时按导入失败报原因。

正文转「# 标题 + 正文」后交给 `parse_markdown`，与本地 md 通道共用切题口径。
"""

from __future__ import annotations

import time
from collections.abc import Callable
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup, Tag

from pressme.bank.ingest.base import ImporterError, ParseOutcome, register_importer
from pressme.bank.ingest.local_file import parse_markdown
from pressme.core.config import settings

USER_AGENT = "pressme/0.1 (local corpus importer)"
ROBOTS_AGENT = "pressme"
POLITE_DELAY_SECONDS = 2.0
_HEADINGS = {"h1": 1, "h2": 2, "h3": 3, "h4": 4, "h5": 5, "h6": 6}
_BLOCKS = {"p", "li", "pre", "blockquote", "td", "dd", "dt", "figcaption"}
_SKIP = {"script", "style", "nav", "footer", "header", "aside", "noscript", "form", "svg", "iframe"}


def _host_of(url: str) -> str:
    return urlsplit(url).netloc


def _validate(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ImporterError(f"仅支持 http/https 绝对地址：{url}")


class _Throttle:
    """同域内容请求的最小间隔。注入 clock/sleep 便于离线验证等待量。"""

    def __init__(
        self,
        delay: float = POLITE_DELAY_SECONDS,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._delay = delay
        self._clock = clock
        self._sleep = sleep
        self._last: dict[str, float] = {}

    def wait(self, host: str) -> float:
        """返回本次实际等待秒数（0 表示未触发延迟）。"""
        now = self._clock()
        previous = self._last.get(host)
        waited = 0.0
        if previous is not None:
            gap = self._delay - (now - previous)
            if gap > 0:
                self._sleep(gap)
                waited = gap
                now += gap
        self._last[host] = now
        return waited


def _block_text(tag: Tag) -> str:
    """块级元素取文本：`pre` 保留换行，其余按空格拼，避免把代码压平。"""
    separator = "\n" if tag.name == "pre" else " "
    return tag.get_text(separator, strip=True)


def html_to_markdown(html: str, *, fallback_title: str) -> str:
    """网页正文 → 准 markdown（只保留 h1-h6 层级与块级文本）。

    不用 `get_text()` 一把梭：切题依赖标题层级，压平后题目边界就没了。
    也不对父/子块同时取文本：命中块级元素后不再下钻，否则同一段文本重复入题。
    """
    soup = BeautifulSoup(html, "lxml")
    for tag in soup.find_all(_SKIP):
        tag.decompose()

    lines: list[str] = []

    def walk(node: Tag) -> None:
        for child in node.children:
            if not isinstance(child, Tag):
                text = str(child).strip()
                if text:
                    lines.append(text)
                continue
            heading_level = _HEADINGS.get(child.name or "")
            if heading_level is not None:
                text = child.get_text(" ", strip=True)
                if text:
                    lines.append(f"{'#' * heading_level} {text}")
                continue
            if (child.name or "") in _BLOCKS:
                text = _block_text(child)
                if text:
                    lines.append(text)
                continue
            walk(child)

    body = soup.body or soup
    walk(body)
    text = "\n".join(lines).strip()
    return text or fallback_title


@register_importer("web_url")
class WebUrlImporter:
    """抓取单个网页并切题。"""

    name = "web_url"

    def __init__(
        self,
        *,
        timeout: float | None = None,
        throttle: _Throttle | None = None,
        client_factory: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self._timeout = settings.url_fetch_timeout_seconds if timeout is None else timeout
        self._throttle = _Throttle() if throttle is None else throttle
        self._client_factory = client_factory or self._default_client

    def _default_client(self) -> httpx.Client:
        return httpx.Client(
            timeout=self._timeout,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )

    def parse(self, source: str) -> ParseOutcome:
        url = str(source).strip()
        _validate(url)
        host = _host_of(url)

        try:
            with self._client_factory() as client:
                self._ensure_robots_allows(client, url)
                self._throttle.wait(host)
                html = self._fetch(client, url)
        except httpx.TimeoutException as exc:
            raise ImporterError(f"抓取超时（{self._timeout:g}s）：{url}") from exc
        except httpx.HTTPError as exc:
            raise ImporterError(f"抓取失败：{url}（{exc}）") from exc

        stem = host or "web"
        markdown = html_to_markdown(html, fallback_title=stem)
        return parse_markdown(markdown, stem=stem, origin=url)

    @staticmethod
    def _ensure_robots_allows(client: httpx.Client, url: str) -> None:
        parts = urlsplit(url)
        robots_url = urljoin(f"{parts.scheme}://{parts.netloc}", "/robots.txt")
        try:
            response = client.get(robots_url)
        except httpx.HTTPError:
            return  # robots 拉不到不阻断：规格只要求尊重「已声明」的规则
        if response.status_code >= 400:
            return
        parser = RobotFileParser()
        parser.parse(response.text.splitlines())
        if not parser.can_fetch(ROBOTS_AGENT, url):
            raise ImporterError(f"目标站 robots.txt 禁止抓取：{url}")

    @staticmethod
    def _fetch(client: httpx.Client, url: str) -> str:
        response = client.get(url)
        if response.status_code >= 400:
            raise ImporterError(f"抓取失败：{url}（HTTP {response.status_code}）")
        content_type = response.headers.get("content-type", "")
        if content_type and "html" not in content_type and "xml" not in content_type:
            raise ImporterError(f"目标不是网页（content-type: {content_type}）：{url}")
        return response.text
