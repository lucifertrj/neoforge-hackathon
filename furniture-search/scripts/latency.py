"""End-to-end latency, one query at a time, including query embedding. Run with nothing else busy."""
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from furniture_search.data import RESULTS, load_queries, split_queries
from furniture_search.dense import VERSIONS
from furniture_search.engine import MODES, SearchEngine

text, (_, test) = load_queries().set_index("query_id")["query"], split_queries()
engines = {"": SearchEngine(version="base")}
if VERSIONS["tuned"]["vectors"].exists():
    engines["_ft"] = SearchEngine(version="tuned")
# Keyword search is the same in both versions, so it is timed once.
modes = [(m, tag) for tag in engines for m in MODES if not (m == "bm25" and tag)]
for q in test[-5:]:  # warm-up
    for mode, tag in modes:
        engines[tag].search(text[q], mode, 10)
# Every mode sees the same queries, interleaved in rotating order, so that changes in
# machine speed affect all modes equally. The reranker is slow, so it gets the first 40.
ms = {m + tag: [] for m, tag in modes}
for n, q in enumerate(np.random.default_rng(1).choice(test, 100, replace=False)):
    turn = n % len(modes)
    for mode, tag in modes[turn:] + modes[:turn]:
        if mode == "rerank" and n >= 40:
            continue
        t = time.perf_counter()
        engines[tag].search(text[int(q)], mode, 10)
        ms[mode + tag].append((time.perf_counter() - t) * 1000)
out = {m: {"p50_ms": round(float(np.percentile(v, 50)), 1),
           "p95_ms": round(float(np.percentile(v, 95)), 1), "queries": len(v)} for m, v in ms.items()}
for m, v in out.items():
    print(m, v)
RESULTS.mkdir(exist_ok=True)
(RESULTS / "latency.json").write_text(json.dumps(out, indent=2))
for eng in engines.values():
    eng.dense.close()
