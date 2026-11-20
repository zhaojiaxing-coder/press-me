"""BM25：切词规范与排序行为。"""

from __future__ import annotations

from pressme.bank.retrieve.bm25 import Bm25Index, Doc, tokenize


def test_tokenize_uses_cjk_bigram_and_ascii_words() -> None:
    assert tokenize("JVM 调优") == ["jvm", "调优"]
    assert tokenize("索引下推") == ["索引", "引下", "下推"]
    assert tokenize("synchronized 锁升级") == ["synchronized", "锁升", "升级"]


def test_single_cjk_char_falls_back_to_unigram() -> None:
    assert tokenize("锁") == ["锁"]
    assert tokenize("锁 升级") == ["锁", "升级"]


def test_punctuation_splits_runs() -> None:
    assert tokenize("GC，可达性") == ["gc", "可达", "达性"]


def test_rank_prefers_documents_with_more_query_terms() -> None:
    docs = [
        Doc(id=1, text="索引下推可以减少回表次数"),
        Doc(id=2, text="索引的底层结构是 B+ 树"),
        Doc(id=3, text="事务隔离级别"),
    ]
    index = Bm25Index(docs)
    hits = index.search("索引 下推", limit=10)

    assert [hit.id for hit in hits] == [1, 2]
    assert hits[0].score > hits[1].score


def test_empty_query_or_empty_index_returns_nothing() -> None:
    assert Bm25Index([Doc(id=1, text="缓存穿透")]).search("") == []
    assert Bm25Index([]).search("缓存") == []


def test_ascii_term_is_case_insensitive() -> None:
    index = Bm25Index([Doc(id=1, text="JVM 内存结构"), Doc(id=2, text="Redis 持久化")])
    assert [hit.id for hit in index.search("jvm")] == [1]
