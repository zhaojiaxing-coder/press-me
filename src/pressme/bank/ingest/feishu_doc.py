"""飞书云文档同步（规格 question-bank「飞书文档同步」）。

只做「拉取 + 转 markdown」，落库与游标编排在 `bank/service.py`。

三条接口（字段名以官方 SDK `lark-oapi 1.8.0` 的响应模型为准，非记忆）：
- `POST /auth/v3/tenant_access_token/internal`  body `{app_id, app_secret}`
  → `{code, msg, tenant_access_token, expire}`
- `GET /drive/v1/files?folder_token=&page_size=&page_token=`
  → `{code, msg, data:{files:[{token,name,type,modified_time,...}], has_more, next_page_token}}`
- `GET /docx/v1/documents/{document_id}/blocks?page_size=&document_revision_id=-1`
  → `{code, msg, data:{items:[Block], has_more, page_token}}`

**为什么不用 `raw_content`**：该接口把标题块压成普通文本行，标题层级丢失后
`parse_markdown` 切不出题。`blocks` 返回自描述的块对象（`heading1..6` 字段非空
即对应级别），据此重建 markdown，切题口径才与本地 md / URL 通道真正一致。

`data.files[].modified_time` 是**毫秒**时间戳，即规格里的增量游标 `update_time`。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from pressme.bank.ingest.base import ImporterError, ParseOutcome
from pressme.bank.ingest.local_file import parse_markdown

API_BASE = "https://open.feishu.cn/open-apis"
PAGE_SIZE = 100
# 只支持新版文档（docx）。旧版 doc / 表格 / 多维表格不是「八股文正文」，
# 遇到时按文档级跳过并在任务结果里给原因，不静默丢弃。
SUPPORTED_DOC_TYPES = frozenset({"docx"})


class FeishuError(ImporterError):
    """飞书侧失败（凭证、权限、网络、接口错误码）。"""


class FeishuConfigError(FeishuError):
    """凭证缺失：配置性错误，必须在 202 之前报 400。"""


@dataclass(frozen=True)
class DocMeta:
    token: str
    name: str
    type: str
    modified_time: int  # 飞书侧毫秒时间戳

    @property
    def source(self) -> str:
        return f"feishu:{self.token}"


class FeishuClient:
    """最小飞书客户端：租户令牌 + 文件夹清单 + 文档纯文本。"""

    def __init__(
        self,
        app_id: str,
        app_secret: str,
        *,
        base_url: str = API_BASE,
        timeout: float = 15.0,
        client_factory: Callable[[], httpx.Client] | None = None,
    ) -> None:
        self._app_id = app_id
        self._app_secret = app_secret
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._client_factory = client_factory or self._default_client
        self._token: str | None = None

    def _default_client(self) -> httpx.Client:
        return httpx.Client(timeout=self._timeout, follow_redirects=True)

    def _call(
        self, client: httpx.Client, method: str, path: str, **kwargs: object
    ) -> dict[str, Any]:
        url = f"{self._base_url}{path}"
        try:
            response = client.request(method, url, **kwargs)  # type: ignore[arg-type]
        except httpx.TimeoutException as exc:
            raise FeishuError(f"飞书接口超时（{self._timeout:g}s）：{path}") from exc
        except httpx.HTTPError as exc:
            raise FeishuError(f"飞书接口不可达：{path}（{exc}）") from exc

        if response.status_code >= 400:
            raise FeishuError(f"飞书接口 HTTP {response.status_code}：{path}")
        payload: dict[str, Any] = response.json()
        code = payload.get("code", 0)
        if code != 0:
            detail = payload.get("msg") or "未给出原因"
            raise FeishuError(f"飞书接口错误 {code}：{detail}（{path}）")
        return payload

    def _tenant_token(self, client: httpx.Client) -> str:
        if self._token:
            return self._token
        payload = self._call(
            client,
            "POST",
            "/auth/v3/tenant_access_token/internal",
            json={"app_id": self._app_id, "app_secret": self._app_secret},
        )
        token = payload.get("tenant_access_token")
        if not token:
            raise FeishuError("飞书未返回 tenant_access_token，请确认应用凭证有效")
        self._token = str(token)
        return self._token

    def _auth_headers(self, client: httpx.Client) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._tenant_token(client)}"}

    def list_docs(self, folder_token: str) -> list[DocMeta]:
        """列出文件夹下全部条目（自动翻页）。只取当前层级，不递归。"""
        docs: list[DocMeta] = []
        page_token: str | None = None
        with self._client_factory() as client:
            while True:
                params: dict[str, str | int] = {
                    "folder_token": folder_token,
                    "page_size": PAGE_SIZE,
                }
                if page_token:
                    params["page_token"] = page_token
                payload = self._call(
                    client,
                    "GET",
                    "/drive/v1/files",
                    params=params,
                    headers=self._auth_headers(client),
                )
                data = payload.get("data") or {}
                for item in data.get("files") or []:
                    docs.append(
                        DocMeta(
                            token=str(item.get("token", "")),
                            name=str(item.get("name", "")),
                            type=str(item.get("type", "")),
                            modified_time=int(item.get("modified_time") or 0),
                        )
                    )
                page_token = data.get("next_page_token") or None
                if not data.get("has_more") or not page_token:
                    break
        return docs

    def blocks(self, doc_token: str) -> list[dict[str, Any]]:
        """拉取文档全部块（自动翻页）。块是自描述的，无需记 block_type 数值。"""
        items: list[dict[str, Any]] = []
        page_token: str | None = None
        with self._client_factory() as client:
            while True:
                params: dict[str, str | int] = {
                    "page_size": PAGE_SIZE,
                    # -1 = 最新版本；不传会拿到某个历史 revision
                    "document_revision_id": -1,
                }
                if page_token:
                    params["page_token"] = page_token
                payload = self._call(
                    client,
                    "GET",
                    f"/docx/v1/documents/{doc_token}/blocks",
                    params=params,
                    headers=self._auth_headers(client),
                )
                data = payload.get("data") or {}
                items.extend(data.get("items") or [])
                page_token = data.get("page_token") or None
                if not data.get("has_more") or not page_token:
                    break
        return items

    def markdown(self, doc_token: str) -> str:
        """文档 → 准 markdown（保留 h1-h6 层级）。"""
        return blocks_to_markdown(self.blocks(doc_token))


_HEADING_FIELDS = {f"heading{level}": level for level in range(1, 7)}
_TEXT_FIELDS = ("text", "bullet", "ordered", "code", "quote", "todo")


def _text_of(node: dict[str, Any]) -> str:
    """Text 对象 → 纯文本：拼接各 text_run.content，丢弃图片/公式等非文本元素。"""
    parts: list[str] = []
    for element in node.get("elements") or []:
        run = element.get("text_run") or {}
        content = run.get("content")
        if content:
            parts.append(str(content))
    return "".join(parts).strip()


def blocks_to_markdown(items: list[dict[str, Any]]) -> str:
    """块列表 → markdown。按 children 的**顺序**递归，不依赖 items 的排列。

    飞书文档的阅读顺序由 `children` 决定，items 只是扁平集合；
    直接遍历 items 会把段落打乱，题面与答案错位。
    """
    by_id = {str(item.get("block_id")): item for item in items if item.get("block_id")}
    lines: list[str] = []

    def emit(block: dict[str, Any]) -> None:
        if block.get("page") is not None:  # 根块：文档标题作 h1 专题
            text = _text_of(block["page"])
            if text:
                lines.append(f"# {text}")
            return
        for field, level in _HEADING_FIELDS.items():
            if block.get(field) is not None:
                text = _text_of(block[field])
                if text:
                    lines.append(f"{'#' * level} {text}")
                return
        for field in _TEXT_FIELDS:
            if block.get(field) is not None:
                text = _text_of(block[field])
                if text:
                    lines.append(text)
                return

    def walk(block: dict[str, Any]) -> None:
        for child_id in block.get("children") or []:
            child = by_id.get(str(child_id))
            if child is None:
                continue
            emit(child)
            walk(child)

    root = next((item for item in items if item.get("page") is not None), None)
    if root is None:  # 兜底：没有 page 块时按 items 顺序输出
        for item in items:
            emit(item)
    else:
        emit(root)
        walk(root)
    return "\n".join(lines)


def to_outcome(content: str, *, doc_name: str, doc_token: str) -> ParseOutcome:
    """文档正文 → ParseOutcome。切题口径与本地 md / URL 通道共用 `parse_markdown`。"""
    return parse_markdown(content, stem=doc_name or doc_token, origin=f"feishu:{doc_token}")
