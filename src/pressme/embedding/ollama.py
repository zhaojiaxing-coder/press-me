"""Ollama 嵌入实现：本地模型，零成本离线备选（规格「切换到本地嵌入」）。"""

from __future__ import annotations

import httpx

from pressme.core.config import settings
from pressme.embedding.base import EmbeddingError, register_embedder

TIMEOUT_SECONDS = 60.0


class OllamaEmbeddingProvider:
    """调用 `/api/embed`（批量接口）。

    维度不在请求里声明，由模型决定（如 `nomic-embed-text` = 768）；写库前由
    服务层比对列宽，不一致时按规格报错而非截断。
    """

    def __init__(self) -> None:
        self.name = "ollama"
        self.model = settings.ollama_embedding_model
        self.base_url = settings.ollama_base_url.rstrip("/")
        self.dimension = self._probe_dimension()

    def _probe_dimension(self) -> int:
        """导入时零成本探一次维度；探不到就按默认 1024 记，等真正嵌入时报错。"""
        try:
            response = httpx.post(
                f"{self.base_url}/api/embed",
                json={"model": self.model, "input": ["dimension probe"]},
                timeout=TIMEOUT_SECONDS,
            )
            embeddings = response.json()["embeddings"]
            return int(len(embeddings[0]))
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            return 1024

    def embed(self, texts: list[str]) -> list[list[float]]:
        try:
            response = httpx.post(
                f"{self.base_url}/api/embed",
                json={"model": self.model, "input": texts},
                timeout=TIMEOUT_SECONDS,
            )
        except httpx.TimeoutException as exc:
            raise EmbeddingError(f"Ollama 嵌入超时：{exc}", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise EmbeddingError(
                f"Ollama 不可达（{self.base_url}）：{exc}", retryable=True
            ) from exc

        if response.status_code == 404:
            raise EmbeddingError(
                f"Ollama 无模型 {self.model}：先执行 `ollama pull {self.model}`",
                retryable=False,
            )
        if response.status_code >= 500:
            raise EmbeddingError(f"Ollama 服务端错误（{response.status_code}）", retryable=True)
        if response.status_code != 200:
            raise EmbeddingError(
                f"Ollama 嵌入失败（{response.status_code}）：{response.text[:200]}",
                retryable=False,
            )

        try:
            return [list(map(float, vector)) for vector in response.json()["embeddings"]]
        except (KeyError, TypeError, ValueError) as exc:
            raise EmbeddingError(f"Ollama 响应结构异常：{response.text[:200]}") from exc


register_embedder("ollama", OllamaEmbeddingProvider)
