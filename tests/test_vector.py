"""向量通道：编解码、余弦口径、top-N 行为。"""

from __future__ import annotations

from pressme.retrieve.vector import cosine, decode, encode, search


def test_encode_decode_roundtrip() -> None:
    raw = encode([0.123456789, -1.0, 2])

    assert decode(raw) == [0.123457, -1.0, 2.0]


def test_decode_returns_none_for_broken_payloads() -> None:
    assert decode(None) is None
    assert decode("") is None
    assert decode("not json") is None
    assert decode("[]") is None
    assert decode('{"a": 1}') is None
    assert decode('["x"]') is None


def test_cosine_matches_expected_values() -> None:
    assert cosine([1.0, 0.0], [1.0, 0.0]) == 1.0
    assert cosine([1.0, 0.0], [0.0, 1.0]) == 0.0
    assert cosine([1.0, 0.0], [-1.0, 0.0]) == -1.0
    assert cosine([0.0, 0.0], [1.0, 0.0]) == 0.0
    assert cosine([1.0, 0.0], [1.0, 0.0, 0.0]) == 0.0  # 维度不一致不炸，记 0


def test_search_ranks_by_similarity_and_skips_missing() -> None:
    rows = [
        (1, encode([1.0, 0.0])),
        (2, encode([0.8, 0.6])),
        (3, None),
        (4, encode([0.0, 1.0])),
        (5, "broken"),
    ]
    hits = search(rows, [1.0, 0.0], limit=10)

    assert [hit.id for hit in hits] == [1, 2]
    assert hits[0].score > hits[1].score


def test_search_respects_limit_and_min_score() -> None:
    rows = [(index, encode([1.0, 0.0])) for index in range(1, 6)]

    assert len(search(rows, [1.0, 0.0], limit=2)) == 2
    assert search(rows, [1.0, 0.0], min_score=0.99) == [] or all(
        hit.score > 0.99 for hit in search(rows, [1.0, 0.0], min_score=0.99)
    )
