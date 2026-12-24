"""Ranking metrics. `ranking` is a list of product ids, best first; `judged` maps
product id to gain (Exact 1.0, Partial 0.5, Irrelevant 0.0) for one query.
A metric is None when the query cannot be scored, and None is left out of averages."""
import math

import numpy as np


def ndcg(ranking, judged, k=10, judged_only=False):
    ideal = sorted((g for g in judged.values() if g > 0), reverse=True)[:k]
    if not ideal:
        return None
    if judged_only:
        ranking = [p for p in ranking if p in judged]
    dcg = sum(judged.get(p, 0.0) / math.log2(i + 2) for i, p in enumerate(ranking[:k]))
    return dcg / sum(g / math.log2(i + 2) for i, g in enumerate(ideal))


def recall(ranking, judged, k=50, min_gain=1.0, capped=False):
    """Share of relevant products in the top k. min_gain=1.0 counts Exact only.
    capped=True divides by min(k, n_relevant), so 1.0 is always reachable."""
    relevant = {p for p, g in judged.items() if g >= min_gain}
    if not relevant:
        return None
    hits = len(relevant.intersection(ranking[:k]))
    return hits / (min(k, len(relevant)) if capped else len(relevant))


def judged_at(ranking, judged, k=10):
    """Share of the top k that has any human label."""
    return sum(p in judged for p in ranking[:k]) / k


METRICS = {
    "ndcg@10": lambda r, j: ndcg(r, j, 10),
    "ndcg@10_judged_only": lambda r, j: ndcg(r, j, 10, judged_only=True),
    "recall@50": lambda r, j: recall(r, j, 50),
    "recall@50_capped": lambda r, j: recall(r, j, 50, capped=True),
    "judged@10": lambda r, j: judged_at(r, j, 10),
}


def score_run(run, qrels, query_ids):
    """Per-query scores: {metric: array aligned with query_ids, NaN = not scorable}."""
    return {
        name: np.array([
            np.nan if (v := fn(run[q], qrels[q])) is None else v for q in query_ids
        ], dtype=float)
        for name, fn in METRICS.items()
    }


def paired_bootstrap(a, b, n=10_000, seed=0):
    """Mean of (a - b) over queries with a 95% confidence interval."""
    d = np.asarray(a) - np.asarray(b)
    d = d[~np.isnan(d)]
    idx = np.random.default_rng(seed).integers(0, len(d), (n, len(d)))
    lo, hi = np.percentile(d[idx].mean(axis=1), [2.5, 97.5])
    return float(d.mean()), float(lo), float(hi)
