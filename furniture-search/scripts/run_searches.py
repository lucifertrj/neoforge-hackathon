"""Run every query through the given modes and save the rankings to artifacts/runs.

Modes ending in _syn use the synonym list. They only search the queries the list changes
and copy the rest from the run without synonyms, so that run has to exist first.
Names containing _ft use the fine-tuned models, for example hybrid_ft and hybrid_ft_syn.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from furniture_search.data import ARTIFACTS, load_queries
from furniture_search.engine import MODES, SearchEngine
from furniture_search.synonyms import expand

queries, engines = load_queries(), {}
out = ARTIFACTS / "runs"
out.mkdir(parents=True, exist_ok=True)
for name in sys.argv[1:] or [*MODES, "hybrid_syn", "rerank_syn"]:
    t = time.time()
    plain, syn = name.removesuffix("_syn"), name.endswith("_syn")
    mode, version = plain.removesuffix("_ft"), "tuned" if plain.endswith("_ft") else "base"
    eng = engines.get(version) or engines.setdefault(version, SearchEngine(version=version))
    pids = eng.products.product_id.to_numpy()
    run = json.loads((out / f"{plain}.json").read_text()) if syn else {}
    todo = [(q, text) for q, text in zip(queries.query_id, queries["query"]) if not syn or expand(text)[1]]
    for q, text in todo:
        run[str(q)] = [int(pids[i]) for i, _ in eng.search(text, mode, 50, synonyms=syn)]
    (out / f"{name}.json").write_text(json.dumps(run))
    print(name, f"{len(todo)} queries searched, {time.time() - t:.0f}s", flush=True)
for eng in engines.values():
    eng.dense.close()
