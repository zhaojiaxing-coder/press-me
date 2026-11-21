"""查询词嵌入的短 TTL / LRU 缓存。

只缓存成功向量；key 由调用方包含 provider、模型、维度与原始查询词。
内部保存不可变 tuple，读写都做拷贝，避免调用方修改缓存内容。
"""

from __future__ import annotations

import time
from collections import OrderedDict
from collections.abc import Callable
from threading import RLock

QueryCacheKey = tuple[str, str, int, str]


class QueryEmbeddingCache:
    def __init__(
        self,
        *,
        ttl_seconds: float,
        max_entries: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_entries = max_entries
        self.clock = clock
        self._values: OrderedDict[QueryCacheKey, tuple[float, tuple[float, ...]]] = OrderedDict()
        self._lock = RLock()

    def get(self, key: QueryCacheKey) -> list[float] | None:
        with self._lock:
            entry = self._values.get(key)
            if entry is None:
                return None
            expires_at, vector = entry
            if expires_at <= self.clock():
                self._values.pop(key, None)
                return None
            self._values.move_to_end(key)
            return list(vector)

    def put(self, key: QueryCacheKey, vector: list[float]) -> None:
        if self.ttl_seconds <= 0 or self.max_entries <= 0:
            return
        now = self.clock()
        with self._lock:
            for expired in [
                item_key
                for item_key, (expires_at, _) in self._values.items()
                if expires_at <= now
            ]:
                self._values.pop(expired, None)
            self._values.pop(key, None)
            while len(self._values) >= self.max_entries:
                self._values.popitem(last=False)
            self._values[key] = (now + self.ttl_seconds, tuple(vector))

    def clear(self) -> None:
        with self._lock:
            self._values.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._values)
