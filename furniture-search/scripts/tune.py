"""Pick the dense query prefix, fusion settings and rerank blend on the dev queries."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from furniture_search import engine as E
from furniture_search.data import load_qrels, load_queries, split_queries
from furniture_search.dense import QUERY_PREFIX
from furniture_search.metrics import score_run

eng, qrels, (dev, _) = E.SearchEngine(version="base"), load_qrels(), split_queries()
text = load_queries().set_index("query_id")["query"]
pids = eng.products.product_id.to_numpy()


def report(name, rows):
    s = score_run({q: [int(pids[i]) for i in r] for q, r in rows.items()}, qrels, dev)
    print(f"{name:32}", *(f"{m} {np.nanmean(s[m]):.4f}" for m in ("ndcg@10", "recall@50", "judged@10")), flush=True)


rows = lambda hits: [i for i, _ in hits]
kw = {q: rows(eng.bm25.search(text[q], 200)) for q in dev}
report("bm25", kw)
runs = {}
for name, prefix in (("no prefix", ""), ("bge prefix", QUERY_PREFIX)):
    eng.dense.prefix = prefix
    runs[name] = {q: rows(eng.dense.search(text[q], 200)) for q in dev}
    report(f"dense, {name}", runs[name])
for name, de in runs.items():
    for depth in (50, 100, 200):
        for k in (10, 60):
            for w in (0.3, 0.5, 0.6, 0.7, 0.8):
                report(f"rrf {name} d{depth} k{k} w{w}",
                       {q: rows(E.rrf([kw[q][:depth], de[q][:depth]], [1 - w, w], k)) for q in dev})
eng.dense.close()
