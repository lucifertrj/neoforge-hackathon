import math


def ndcg(ranked_ids, judged, k=10):
    """How close the top k is to the best possible order. Unjudged products count as 0."""
    dcg = sum(judged.get(p, 0.0) / math.log2(i + 2) for i, p in enumerate(ranked_ids[:k]))
    ideal = sorted(judged.values(), reverse=True)[:k]
    best = sum(g / math.log2(i + 2) for i, g in enumerate(ideal))
    return dcg / best if best else 0.0


def recall(ranked_ids, judged, k=50):
    """Share of the Exact products found in the top k (out of at most k)."""
    exact = {p for p, g in judged.items() if g == 1.0}
    if not exact:
        return None
    return len(exact & set(ranked_ids[:k])) / min(len(exact), k)
