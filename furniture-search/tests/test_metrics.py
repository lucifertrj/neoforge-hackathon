import math

import numpy as np
import pytest

from furniture_search.data import load_qrels, split_queries
from furniture_search.metrics import judged_at, ndcg, paired_bootstrap, recall

J = {1: 1.0, 2: 0.5, 3: 0.0}


def test_ndcg_perfect_and_reversed():
    assert ndcg([1, 2, 3], J) == pytest.approx(1.0)
    ideal = 1 + 0.5 / math.log2(3)
    assert ndcg([3, 2, 1], J) == pytest.approx((0.5 / math.log2(3) + 1 / 2) / ideal)


def test_ndcg_ideal_uses_all_labels_not_just_retrieved():
    assert ndcg([2], J) == pytest.approx(0.5 / (1 + 0.5 / math.log2(3)))


def test_unjudged_counts_as_zero_unless_judged_only():
    assert ndcg([99, 1, 2], J) < 1
    assert ndcg([99, 1, 2], J, judged_only=True) == pytest.approx(1.0)


def test_unscorable_queries_are_none():
    assert ndcg([1], {1: 0.0}) is None
    assert recall([2], {2: 0.5}) is None


def test_recall_exact_only_and_cap():
    j = {i: 1.0 for i in range(100)} | {500: 0.5}
    assert recall(list(range(50)), j) == pytest.approx(0.5)
    assert recall(list(range(50)), j, capped=True) == pytest.approx(1.0)
    assert recall([500], j) == 0


def test_judged_at():
    assert judged_at([1, 2, 98, 99], J, k=4) == 0.5


def test_bootstrap_ignores_nan():
    mean, lo, hi = paired_bootstrap([1, np.nan, 1], [0, 0, 0])
    assert mean == lo == hi == 1


def test_qrels_and_split():
    qrels = load_qrels()
    assert len(qrels) == 480
    assert sum(map(len, qrels.values())) == 233_448 - 1_575
    dev, test = split_queries()
    assert len(dev) == 160 and len(test) == 320 and not set(dev) & set(test)
