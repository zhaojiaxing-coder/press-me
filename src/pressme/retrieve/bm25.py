"""BM25 关键词通道。

规格见 question-bank「混合检索接口」：
- 切词确定且索引与查询一致：中文按字符 bigram，ASCII 连续字母/数字按词，零外部依赖；
- 在标题、正文、答案、标签四字段上建索引。

索引在查询时按候选集构建：千题量级一次性构建的成本远低于维护持久索引的一致性风险。
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

_CJK_START, _CJK_END = "\u4e00", "\u9fff"
_ASCII_WORD = set("abcdefghijklmnopqrstuvwxyz0123456789_+#")


@dataclass(frozen=True)
class Doc:
    id: int
    text: str


@dataclass(frozen=True)
class Hit:
    id: int
    score: float


def tokenize(text: str) -> list[str]:
    """中文 bigram + ASCII 词。单字中文退化为 unigram，标点与空白作分隔。"""
    tokens: list[str] = []

    def flush_ascii(buf: list[str]) -> None:
        if buf:
            tokens.append("".join(buf))
            buf.clear()

    def flush_cjk(buf: list[str]) -> None:
        if len(buf) == 1:
            tokens.append(buf[0])
        elif len(buf) > 1:
            tokens.extend(buf[i] + buf[i + 1] for i in range(len(buf) - 1))
        buf.clear()

    ascii_buf: list[str] = []
    cjk_buf: list[str] = []

    for raw in text.lower():
        if raw in _ASCII_WORD:
            flush_cjk(cjk_buf)
            ascii_buf.append(raw)
        elif _CJK_START <= raw <= _CJK_END:
            flush_ascii(ascii_buf)
            cjk_buf.append(raw)
        else:
            flush_ascii(ascii_buf)
            flush_cjk(cjk_buf)

    flush_ascii(ascii_buf)
    flush_cjk(cjk_buf)
    return tokens


class Bm25Index:
    """经典 BM25（k1=1.5, b=0.75），索引时预计算 df 与文档长度。"""

    def __init__(self, docs: Sequence[Doc], *, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self._postings: dict[str, dict[int, int]] = defaultdict(dict)
        self._lengths: dict[int, int] = {}

        for doc in docs:
            tokens = tokenize(doc.text)
            self._lengths[doc.id] = len(tokens)
            for term, count in Counter(tokens).items():
                self._postings[term][doc.id] = count

        self._total = len(docs)
        self._avg_len = (sum(self._lengths.values()) / self._total) if self._total else 0.0

    def search(self, query: str, limit: int = 50) -> list[Hit]:
        terms = {term for term in tokenize(query) if term}
        if not terms or self._total == 0 or self._avg_len == 0:
            return []

        scores: dict[int, float] = defaultdict(float)
        for term in terms:
            postings = self._postings.get(term)
            if not postings:
                continue

            df = len(postings)
            idf = math.log(1.0 + (self._total - df + 0.5) / (df + 0.5))
            for doc_id, tf in postings.items():
                length = self._lengths[doc_id]
                denom = tf + self.k1 * (1 - self.b + self.b * length / self._avg_len)
                scores[doc_id] += idf * tf * (self.k1 + 1) / denom

        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        return [Hit(id=doc_id, score=score) for doc_id, score in ranked[:limit]]
