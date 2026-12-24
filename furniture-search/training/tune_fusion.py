"""Choose the tuned model's settings from the out-of-fold rankings that biencoder.py saved."""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from furniture_search.bm25 import BM25Search
from furniture_search.data import ARTIFACTS, load_products, load_qrels, load_queries, split_queries
from furniture_search.engine import FUSION_DEPTH, rrf
from furniture_search.metrics import paired_bootstrap, score_run

qrels, (dev, _), products = load_qrels(), split_queries(), load_products()
text, pids = load_queries().set_index("query_id")["query"], products.product_id.to_numpy()
saved = json.loads((ARTIFACTS / "finetune" / "cv_runs.json").read_text())
models = {"base": saved["base"]}
for key in saved:
    if key.endswith("/0"):
        name = key[:-2]
        models[name] = {q: r for f in range(5) for q, r in saved.get(f"{name}/{f}", {}).items()}
models = {n: {int(q): r for q, r in m.items()} for n, m in models.items() if len(m) == len(dev)}
bm25 = BM25Search(products.text.tolist())
kw = {q: [int(pids[i]) for i, _ in bm25.search(text[q], FUSION_DEPTH)] for q in dev}


def score(run):
    return score_run(run, qrels, dev)


def fused(run, k, w):
    return score({q: [d for d, _ in rrf([kw[q], run[q][:FUSION_DEPTH]], [1 - w, w], k)] for q in dev})


base = fused(models["base"], 10, 0.6)
print("columns: NDCG@10, labelled only, Recall@50; last: NDCG@10 against the current hybrid")
for name, run in models.items():
    rows = {"dense alone": score(run)}
    rows |= {f"k{k} w{w}": fused(run, k, w) for k in (10, 30, 60) for w in (0.5, 0.6, 0.7, 0.8, 0.9)}
    print(f"\n{name}")
    best = sorted(list(rows)[1:], key=lambda r: -np.nanmean(rows[r]["ndcg@10"]))[:3]
    for r in ["dense alone", *best]:
        s = rows[r]
        print(f"  {r:12}", *(f"{np.nanmean(s[m]):.4f}" for m in ("ndcg@10", "ndcg@10_judged_only", "recall@50")),
              "  {:+.4f} [{:+.4f}, {:+.4f}]".format(*paired_bootstrap(s["ndcg@10"], base["ndcg@10"])))
