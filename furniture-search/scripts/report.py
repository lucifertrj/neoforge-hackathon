"""Score the saved rankings and write results/report.md, metrics.json and per_query.csv."""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from furniture_search.bm25 import tokenize
from furniture_search.data import ARTIFACTS, RESULTS, load_products, load_qrels, load_queries, split_queries
from furniture_search.metrics import paired_bootstrap, score_run
from furniture_search.synonyms import expand

LABEL = {"bm25": "BM25 (baseline)", "dense": "Dense", "hybrid": "Hybrid", "rerank": "Hybrid + reranker",
         "hybrid_syn": "Hybrid + synonyms", "rerank_syn": "Hybrid + synonyms + reranker",
         "dense_ft": "Fine-tuned dense", "hybrid_ft": "Fine-tuned hybrid", "hybrid_ft_syn": "Fine-tuned hybrid + synonyms",
         "rerank_ft": "Fine-tuned hybrid + reranker", "rerank_ft_syn": "Fine-tuned hybrid + synonyms + reranker"}
qrels, (dev, test) = load_qrels(), split_queries()
queries = load_queries().set_index("query_id")["query"]
runs = {m: {int(q): r for q, r in json.loads((ARTIFACTS / "runs" / f"{m}.json").read_text()).items()}
        for m in LABEL if (ARTIFACTS / "runs" / f"{m}.json").exists()}
scores = {m: score_run(r, qrels, test) for m, r in runs.items()}
latency = json.loads((RESULTS / "latency.json").read_text()) if (RESULTS / "latency.json").exists() else {}

# Query types by a fixed rule: a digit, else a word found in under 10 products, else other. A heuristic: common brands land in "other".
df = {}
for doc in tokenize(load_products().text.tolist()):
    for t in set(doc):
        df[t] = df.get(t, 0) + 1


def query_type(q):
    if re.search(r"\d", q):
        return "number or size"
    if min((df.get(t, 0) for t in tokenize([q])[0]), default=0) < 10:
        return "rare word (product name or typo)"
    return "other (mostly descriptive)"


frame = pd.DataFrame({"query_id": test, "query": [queries[q] for q in test]})
frame["type"] = frame["query"].map(query_type)
for m, s in scores.items():
    frame[f"{m}_ndcg@10"] = s["ndcg@10"]
frame.round(4).to_csv(RESULTS / "per_query.csv", index=False)

n = {k: int((~np.isnan(scores["bm25"][k])).sum()) for k in scores["bm25"]}
out = [f"# Results on the {len(test)} test queries\n",
       "| Variant | NDCG@10 | Recall@50 | Recall@50, capped | Labelled in top 10 | NDCG@10, labelled only | p50 latency | p95 latency |",
       "|---|---|---|---|---|---|---|---|"]
for m, s in scores.items():
    lat = latency.get(m, {})
    out.append(f"| {LABEL[m]} | " + " | ".join(f"{np.nanmean(s[k]):.3f}" for k in
               ("ndcg@10", "recall@50", "recall@50_capped")) +
               f" | {np.nanmean(s['judged@10']):.0%} | {np.nanmean(s['ndcg@10_judged_only']):.3f}"
               f" | {lat.get('p50_ms', '-')} ms | {lat.get('p95_ms', '-')} ms |")
out.append(f"\nNDCG@10 covers {n['ndcg@10']} queries; Recall@50 covers the {n['recall@50']} with at least one Exact match.\n")

out += ["## Differences between variants, with 95% confidence intervals\n",
        "| Comparison | NDCG@10 | NDCG@10, labelled only | Recall@50 |", "|---|---|---|---|"]
pairs = [(m, "bm25") for m in scores if m != "bm25"] + ([("hybrid", "dense")] if "hybrid" in scores else []) \
    + ([("rerank", "hybrid")] if "rerank" in scores else []) \
    + [(f"{m}_syn", m) for m in ("hybrid", "rerank", "hybrid_ft", "rerank_ft") if f"{m}_syn" in scores] \
    + [(f"{m}_ft", m) for m in ("dense", "hybrid", "rerank") if f"{m}_ft" in scores] \
    + ([("rerank_ft", "hybrid_ft")] if "rerank_ft" in scores else [])
for a, b in pairs:
    cells = ["{:+.3f} [{:+.3f}, {:+.3f}]".format(*paired_bootstrap(scores[a][k], scores[b][k]))
             for k in ("ndcg@10", "ndcg@10_judged_only", "recall@50")]
    out.append(f"| {LABEL[a]} vs {LABEL[b]} | {' | '.join(cells)} |")

out += ["\n## By query type (mean NDCG@10)\n",
        "| Type | Queries | " + " | ".join(LABEL[m] for m in scores) + " |", "|---|---|" + "---|" * len(scores)]
for t, g in frame.groupby("type"):
    out.append(f"| {t} | {len(g)} | " + " | ".join(f"{g[f'{m}_ndcg@10'].mean():.3f}" for m in scores) + " |")

if "hybrid_syn" in runs:
    every = {m: dict(zip(dev + test, score_run(r, qrels, dev + test)["ndcg@10"])) for m, r in runs.items()}
    fired = [q for q in dev + test if expand(queries[q])[1]]
    out += ["\n## Queries the synonym list changes (NDCG@10)\n",
            f"{len(fired)} of {len(dev + test)} queries, {sum(q in test for q in fired)} of them in the test set.\n",
            "| Query | Set | Added | Hybrid | With synonyms | Reranked | With synonyms |", "|---|---|---|---|---|---|---|"]
    out += [f"| {queries[q]} | {'test' if q in test else 'tuning'} | {', '.join(expand(queries[q])[1])} | "
            + " | ".join(f"{every[m][q]:.2f}" for m in ("hybrid", "hybrid_syn", "rerank", "rerank_syn") if m in every) + " |"
            for q in fired]

gap = frame["dense_ndcg@10"] - frame["bm25_ndcg@10"]
out += ["\n## Dense vs BM25, query by query\n",
        f"By more than 0.05, dense wins {int((gap > 0.05).sum())}, BM25 wins {int((gap < -0.05).sum())}, "
        f"{int((gap.abs() <= 0.05).sum())} are within 0.05.\n"]
for title, idx in (("Biggest dense wins", gap.nlargest(10).index), ("Biggest BM25 wins", gap.nsmallest(10).index)):
    out += [f"**{title}**\n", "| Query | Type | BM25 | Dense | Hybrid |", "|---|---|---|---|---|"]
    out += [f"| {r['query']} | {r['type']} | {r['bm25_ndcg@10']:.2f} | {r['dense_ndcg@10']:.2f} | {r['hybrid_ndcg@10']:.2f} |"
            for _, r in frame.loc[idx].iterrows()] + [""]
(RESULTS / "report.md").write_text("\n".join(out), encoding="utf-8")
(RESULTS / "metrics.json").write_text(json.dumps(
    {m: {k: round(float(np.nanmean(v)), 4) for k, v in s.items()} for m, s in scores.items()}, indent=2))
print("\n".join(out))
