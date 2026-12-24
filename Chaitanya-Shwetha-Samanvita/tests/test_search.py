from furniture_search.bm25 import BM25
from furniture_search.engine import rrf
from furniture_search.metrics import ndcg, recall


def test_bm25_finds_matching_words():
    index = BM25(["red sofa", "oak table", "blue chairs"])
    assert index.search("chair") == [2]
    assert index.search("lamp") == []


def test_rrf_prefers_items_in_both_lists():
    assert rrf([[1, 2], [2, 3]])[0] == 2


def test_ndcg():
    judged = {10: 1.0, 11: 0.5}
    assert ndcg([10, 11], judged) == 1.0
    assert ndcg([99], judged) == 0.0
    assert ndcg([11, 10], judged) < 1.0


def test_recall():
    assert recall([1, 2], {1: 1.0, 3: 1.0}) == 0.5
    assert recall([1], {1: 0.5}) is None
