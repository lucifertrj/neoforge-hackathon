import re
import time

import numpy as np
import pandas as pd

from .config import ROOT
from .data import load_labels, load_queries
from .engine import Engine
from .metrics import ndcg, recall


def main():
    engine = Engine()
    queries, labels = load_queries(), load_labels()
    ids = engine.products["product_id"].to_numpy()
    variants = {"BM25": engine.keyword, "Dense": engine.dense,
                "Hybrid RRF": engine.hybrid, "Hybrid + rerank": engine.rerank}
    rows = []
    for name, search in variants.items():
        search("warm up")
        print("Running", name, flush=True)
        for q in queries.itertuples():
            start = time.perf_counter()
            found = search(q.query)
            ms = (time.perf_counter() - start) * 1000
            ranked = [int(ids[i]) for i in found]
            judged = labels.get(q.query_id, {})
            rows.append({"variant": name, "query": q.query, "ndcg10": ndcg(ranked, judged),
                         "recall50": recall(ranked, judged), "ms": ms})
    df = pd.DataFrame(rows)
    df.to_csv(ROOT / "results" / "per_query.csv", index=False)

    out = [f"# Results on {len(queries)} WANDS queries, {len(ids)} products", "",
           "| Variant | NDCG@10 | Recall@50 | p95 latency (ms) |", "|---|---|---|---|"]
    for name in variants:
        d = df[df.variant == name]
        out.append(f"| {name} | {d.ndcg10.mean():.3f} | {d.recall50.mean():.3f} "
                   f"| {np.percentile(d.ms, 95):.0f} |")

    wide = df.pivot_table(index="query", columns="variant", values="ndcg10")
    rng = np.random.default_rng(0)
    out += ["", "## Is the gain over BM25 real? (95% bootstrap interval, NDCG@10)", ""]
    for name in list(variants)[1:]:
        diff = (wide[name] - wide["BM25"]).to_numpy()
        means = rng.choice(diff, (5000, len(diff))).mean(axis=1)
        low, high = np.percentile(means, [2.5, 97.5])
        out.append(f"- {name}: {diff.mean():+.3f} (from {low:+.3f} to {high:+.3f})")

    diff = wide["Dense"] - wide["BM25"]
    has_number = pd.Series([bool(re.search(r"\d", q)) for q in wide.index], index=wide.index)
    out += ["", "## Where dense wins and where BM25 wins", "",
            "| Query type | Queries | Dense wins | BM25 wins | Tie | BM25 NDCG | Dense NDCG |",
            "|---|---|---|---|---|---|---|"]
    for label, mask in [("Has a number", has_number), ("Words only", ~has_number)]:
        d, w = diff[mask], wide[mask]
        out.append(f"| {label} | {mask.sum()} | {(d > 0.05).sum()} | {(d < -0.05).sum()} "
                   f"| {(d.abs() <= 0.05).sum()} | {w.BM25.mean():.3f} | {w.Dense.mean():.3f} |")
    for title, series in [("Biggest dense wins", diff.nlargest(8)),
                          ("Biggest BM25 wins", diff.nsmallest(8))]:
        out += ["", f"### {title}", ""]
        out += [f"- {q}: BM25 {wide.BM25[q]:.2f}, dense {wide.Dense[q]:.2f}" for q in series.index]
    report = "\n".join(out) + "\n"
    (ROOT / "results" / "report.md").write_text(report, encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
