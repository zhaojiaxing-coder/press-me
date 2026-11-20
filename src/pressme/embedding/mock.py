"""确定性 mock 嵌入：文本 hash 派生固定向量，无网络无密钥。

用于 CI 与本地无 Key 环境（规格「离线 mock」）：同文本同向量、维度可配，
使检索排序、RRF 融合与降级用例可复现。
"""

from __future__ import annotations

import hashlib
import random

from pressme.embedding.base import register_embedder


class MockEmbeddingProvider:
    """`blake2b(text)` 定种子 → 单位化随机向量。

    向量方向只由文本决定，与调用顺序、进程、机器无关。
    """

    def __init__(self, dimension: int = 1024) -> None:
        self.name = "mock"
        self.dimension = dimension

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._one(text) for text in texts]

    def _one(self, text: str) -> list[float]:
        digest = hashlib.blake2b(text.encode("utf-8"), digest_size=8).digest()
        rng = random.Random(int.from_bytes(digest, "big"))
        raw = [rng.uniform(-1.0, 1.0) for _ in range(self.dimension)]
        norm = sum(value * value for value in raw) ** 0.5 or 1.0
        return [value / norm for value in raw]


register_embedder("mock", MockEmbeddingProvider)
