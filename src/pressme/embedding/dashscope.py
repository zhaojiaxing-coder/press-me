"""DashScope 嵌入实现（默认）：`text-embedding-v3`，1024 维。

只在本文件 import HTTP 客户端；上层一律经 `EmbeddingProvider` 协议调用。
"""

from __future__ import annotations

import httpx

from pressme.core.config import settings
from pressme.embedding.base import EmbeddingError, register_embedder

ENDPOINT = (
    "https://dashscope.aliyuncs.com/api/v1/services/embeddings/text-embedding/text-embedding"
)
# text-embedding-v3 单次上限 10 条：超出直接 400，故在客户端侧分批
BATCH_SIZE = 10
TIMEOUT_SECONDS = 30.0


class DashScopeEmbeddingProvider:
    def __init__(self) -> None:
        self.name = "dashscope"
        self.dimension = 1024
        self.model = settings.dashscope_embedding_model
        self.api_key = settings.dashscope_api_key

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not self.api_key:
            raise EmbeddingError(
                "未配置 PRESSME_DASHSCOPE_API_KEY：无法调用 DashScope 嵌入"
                "（可改用 PRESSME_EMBEDDING_PROVIDER=ollama 或 mock）",
                retryable=False,
            )
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            vectors.extend(self._call(texts[start : start + BATCH_SIZE]))
        return vectors

    def _call(self, texts: list[str]) -> list[list[float]]:
        payload = {
            "model": self.model,
            "input": {"texts": texts},
            "parameters": {"dimension": self.dimension, "text_type": "document"},
        }
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            response = httpx.post(
                ENDPOINT, json=payload, headers=headers, timeout=TIMEOUT_SECONDS
            )
        except httpx.TimeoutException as exc:
            raise EmbeddingError(f"DashScope 嵌入超时：{exc}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"DashScope 嵌入网络错误：{exc}", retryable=True) from exc

        if response.status_code == 429:
            raise EmbeddingError("DashScope 嵌入被限流（429）", retryable=True)
        if response.status_code in (401, 403):
            raise EmbeddingError(
                f"DashScope 嵌入认证失败（{response.status_code}）：检查 PRESSME_DASHSCOPE_API_KEY",
                retryable=False,
            )
        if response.status_code >= 500:
            raise EmbeddingError(
                f"DashScope 嵌入服务端错误（{response.status_code}）", retryable=True
            )
        if response.status_code != 200:
            raise EmbeddingError(
                f"DashScope 嵌入失败（{response.status_code}）：{response.text[:200]}",
                retryable=False,
            )

        try:
            items = response.json()["output"]["embeddings"]
        except (KeyError, ValueError) as exc:
            raise EmbeddingError(f"DashScope 响应结构异常：{response.text[:200]}") from exc

        # 按 text_index 归位：响应顺序不作保证
        ordered = sorted(items, key=lambda item: item["text_index"])
        return [item["embedding"] for item in ordered]


register_embedder("dashscope", DashScopeEmbeddingProvider)
