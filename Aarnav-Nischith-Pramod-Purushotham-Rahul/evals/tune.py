"""Choose the search settings by staged grid search, then judge them on other papers.

    python -m evals.tune

Queries are the sentences of each paper's abstract, and the right answer is that paper.
Abstracts are hidden from the search, so the match has to come from the body text. The
papers are split in half: one half chooses the settings, the other half judges them.

Saves evals/results/tuning.json, and data/tuned.json, which the application then uses.
"""
from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass
from itertools import product
from math import comb
from statistics import mean

from cite_scout.chunking import SENTENCE
from cite_scout.config import Settings
from cite_scout.index import BM25, Index, make_embedder, rrf
from cite_scout.library import load_library, squash
from cite_scout.models import Paper

from .common import RESULTS

SEED = 7
DEPTH = 50   # longest list the grid needs
CUTOFF = 10  # MRR@10
K1, B = (0.9, 1.2, 1.5, 2.0), (0.4, 0.75)
WEIGHTS, KS, POOLS = (0.5, 1, 2, 3), (1, 10, 60), (10, 30, 50)


@dataclass
class Query:
    text: str
    paper_id: str


def make_queries(papers: list[Paper]) -> list[Query]:
    return [Query(s.strip(), p.paper_id) for p in papers
            for s in SENTENCE.split(p.abstract) if len(s.split()) >= 8]


def split_papers(papers: list[Paper]) -> tuple[set[str], set[str]]:
    """Whole papers go to one half, so the judging half holds papers never tuned on."""
    ids = sorted(p.paper_id for p in papers)
    random.Random(SEED).shuffle(ids)
    return set(ids[::2]), set(ids[1::2])


def reciprocal_rank(ranking: list[str], paper_id: str) -> float:
    for place, chunk_id in enumerate(ranking[:CUTOFF], 1):
        if chunk_id.rsplit(":", 1)[0] == paper_id:
            return 1 / place
    return 0.0


def mcnemar(a_only: int, b_only: int) -> float:
    """Exact two-sided p-value for paired right/wrong outcomes."""
    n = a_only + b_only
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(min(a_only, b_only) + 1)) / 2 ** n)


def interval(scores: list[float], groups: list[str], rounds: int = 2000) -> list[float]:
    """95% bootstrap interval that resamples papers, since sentences of one paper are alike."""
    by_group: dict[str, list[float]] = {}
    for value, group in zip(scores, groups):
        by_group.setdefault(group, []).append(value)
    names, rng = list(by_group), random.Random(SEED)
    means = sorted(mean(v for g in rng.choices(names, k=len(names)) for v in by_group[g])
                   for _ in range(rounds))
    return [means[int(0.025 * rounds)], means[int(0.975 * rounds) - 1]]


def tune(index: Index, papers: list[Paper]) -> dict:
    start = time.perf_counter()
    queries = make_queries(papers)
    tune_ids, judge_ids = split_papers(papers)
    half = {"tune": [i for i, q in enumerate(queries) if q.paper_id in tune_ids],
            "judge": [i for i, q in enumerate(queries) if q.paper_id in judge_ids]}
    if not half["tune"] or not half["judge"]:
        raise SystemExit("Too few abstracts to tune on. Run the ingest step first.")

    names = [c.chunk_id for c in index.chunks]
    flat = [squash(c.text) for c in index.chunks]
    front = {i for i, c in enumerate(index.chunks) if c.section.lower() in ("abstract", "front matter")}
    hidden = [front | {i for i, text in enumerate(flat) if squash(q.text) in text} for q in queries]
    everything = set(range(len(names)))

    def ranked(ids: list[int], i: int) -> list[str]:
        return [names[c] for c in ids if c not in hidden[i]][:DEPTH]

    dense = [ranked(index.dense(index.embedder.query(q.text), DEPTH + len(hidden[i]), None), i)
             for i, q in enumerate(queries)]
    texts = [c.search_text for c in index.chunks]

    def keyword(k1: float, b: float) -> list[list[str]]:
        bm25 = BM25(texts, k1, b)
        return [ranked(bm25.search(q.text, DEPTH, everything - hidden[i]), i) for i, q in enumerate(queries)]

    def scores(rankings: list[list[str]]) -> list[float]:
        return [reciprocal_rank(r, q.paper_id) for r, q in zip(rankings, queries)]

    def objective(values: list[float]) -> float:
        return mean(values[i] for i in half["tune"])

    # Stage 1: BM25 alone. Stage 2: fusion, with the chosen BM25 fixed. max() keeps the
    # first of tied settings, so ties go to the smaller values.
    lists = {(k1, b): keyword(k1, b) for k1, b in product(K1, B)}
    bm25_grid = {key: scores(r) for key, r in lists.items()}
    k1, b = max(bm25_grid, key=lambda key: objective(bm25_grid[key]))
    best_bm25 = lists[k1, b]
    fusion_grid = {(w, k, pool): scores([rrf([d[:pool], s[:pool]], k, [w, 1])
                                         for d, s in zip(dense, best_bm25)])
                   for w, k, pool in product(WEIGHTS, KS, POOLS)}
    w, k, pool = max(fusion_grid, key=lambda key: objective(fusion_grid[key]))
    default_bm25 = lists[1.2, 0.75]
    final = {
        "dense": scores(dense), "bm25": bm25_grid[k1, b], "hybrid": fusion_grid[w, k, pool],
        "default": scores([rrf([d[:30], s[:30]], 60) for d, s in zip(dense, default_bm25)])}

    def judged(values: list[float]) -> dict:
        part = [values[i] for i in half["judge"]]
        return {"tune": objective(values), "judge": mean(part),
                "top1": mean(float(v == 1) for v in part),
                "interval": interval(part, [queries[i].paper_id for i in half["judge"]])}

    def compare(x: str, y: str) -> dict:
        pairs = [(final[x][i] == 1, final[y][i] == 1) for i in half["judge"]]
        only_x, only_y = sum(a and not c for a, c in pairs), sum(c and not a for a, c in pairs)
        return {"first_only": only_x, "second_only": only_y, "p": mcnemar(only_x, only_y)}

    return {
        "best": {"dense_weight": w, "rrf_k": k, "pool": pool, "bm25_k1": k1, "bm25_b": b},
        "embedder": index.embedder.name, "papers": len(papers), "chunks": len(names),
        "queries": {name: len(ids) for name, ids in half.items()},
        "trials": len(bm25_grid) + 1 + len(fusion_grid),
        "methods": {name: judged(values) for name, values in final.items()},
        "tests": {other: compare("hybrid", other) for other in ("dense", "bm25", "default")},
        "bm25_grid": [[*key, objective(v)] for key, v in bm25_grid.items()],
        "fusion_grid": [[*key, objective(v)] for key, v in fusion_grid.items()],
        "seconds": round(time.perf_counter() - start, 1)}


def main() -> None:
    s = Settings()
    result = tune(Index.from_settings(s, make_embedder(s)), load_library(s))
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "tuning.json").write_text(json.dumps(result, indent=1))
    (s.data_dir / "tuned.json").write_text(json.dumps(result["best"], indent=1))
    print(f"{result['trials']} settings, {result['queries']['tune']} tuning and "
          f"{result['queries']['judge']} judging queries, {result['seconds']} s")
    for name, m in result["methods"].items():
        low, high = m["interval"]
        print(f"{name:<8} MRR@10 tuning {m['tune']:.3f}  judging {m['judge']:.3f} "
              f"({low:.3f} to {high:.3f})  first place {m['top1']:.1%}")
    print("Chosen:", result["best"], "\nThe application now uses these settings.")


if __name__ == "__main__":
    main()
