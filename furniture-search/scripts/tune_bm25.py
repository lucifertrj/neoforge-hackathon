"""Pick BM25 settings on the dev queries."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from furniture_search.bm25 import BM25Search, tokenize
from furniture_search.data import load_products, load_qrels, load_queries, split_queries
from furniture_search.metrics import score_run

products, qrels = load_products(), load_qrels()
pids, (dev, _) = products.product_id.to_numpy(), split_queries()
text = load_queries().set_index("query_id")["query"]
tokens = tokenize(products.text.tolist())
for k1 in (0.6, 0.9, 1.2, 1.5, 2.0):
    for b in (0.3, 0.5, 0.75, 0.9):
        engine = BM25Search(None, k1, b, tokens)
        run = {q: [int(pids[i]) for i, _ in engine.search(text[q], 50)] for q in dev}
        s = score_run(run, qrels, dev)
        print(k1, b, *(f"{m} {np.nanmean(s[m]):.4f}" for m in ("ndcg@10", "recall@50")), flush=True)
