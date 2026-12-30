"""Compare the citation graph with Semantic Scholar's lists. Needs no language model.

    python -m evals.graph_check

It runs the graph lane of Solution D as a user would reach it, from the wording of each
question. Every difference is printed with the reference text behind it, so a person can
decide which side is right. Saves evals/results/graph_check.json.
"""
from __future__ import annotations

import json
import time
from statistics import mean

from cite_scout.config import Settings
from cite_scout.graph import CitationGraph, parse_query
from cite_scout.library import load_library

from .common import GRAPH_GOLD, RESULTS, load_questions, score_set


def main() -> None:
    s = Settings()
    papers = load_library(s)
    graph = CitationGraph.load(papers, s.graph_path)
    name = {p.paper_id: p.aliases[0] for p in papers}
    gold = json.loads(GRAPH_GOLD.read_text())
    rows = []
    start = time.perf_counter()
    for q in load_questions("graph"):
        query, key = parse_query(q["question"], papers), gold[q["id"]]
        row = {"id": q["id"], "question": q["question"], "recognised": query is not None, "f1": None}
        if query and key["answer"] is not None:
            found, expected = set(graph.run(query)) - set(key["unknown_papers"]), set(key["answer"])
            row |= {"f1": score_set(found, expected), "only_graph": sorted(name[p] for p in found - expected),
                    "only_key": sorted(name[p] for p in expected - found)}
        rows.append(row)
    scored = [r["f1"] for r in rows if r["f1"] is not None]
    result = {"questions": rows, "links": graph.edge_count, "recognised": sum(r["recognised"] for r in rows),
              "scored": len(scored), "exact": sum(f == 1 for f in scored), "mean_f1": mean(scored),
              "no_list_in_key": sorted(name[p] for p in next(iter(gold.values()))["unknown_papers"]),
              "seconds": round(time.perf_counter() - start, 3)}
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "graph_check.json").write_text(json.dumps(result, indent=1))
    for r in rows:
        state = "not recognised" if not r["recognised"] else f"F1 {r['f1']:.2f}" if r["f1"] is not None else "unscored"
        print(f"{r['id']} {state:<15} {r['question']}")
        for side in ("only_graph", "only_key"):
            if r.get(side):
                print(f"      {side.replace('_', ' ')}: {', '.join(r[side])}")
    print(f"\n{result['recognised']} of {len(rows)} recognised, {result['exact']} of {len(scored)} identical "
          f"to the key, mean F1 {result['mean_f1']:.2f}, {graph.edge_count} links")


if __name__ == "__main__":
    main()
