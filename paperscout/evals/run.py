"""Run every question through each approach and save the answers, references, tokens and seconds.

    python evals/run.py                       # all approaches
    python evals/run.py baseline solution_a   # some of them

Answer correctness is scored by hand afterwards (evals/scores.csv), as the case study asks.
Here we only measure what code can check honestly:
  paper hit  = did the approach cite at least one of the papers the question is about?
  refusal ok = for questions the index cannot answer, did it say so (or point to a new paper)?
"""
from __future__ import annotations

import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from paperscout import (baseline, solution_a_corrective, solution_b_agent, solution_c_router_agent,  # noqa: E402
                        solution_d_graph_agent, tools)

HERE = Path(__file__).resolve().parent
APPROACHES = {"baseline": baseline.run, "solution_a": solution_a_corrective.run, "solution_b": solution_b_agent.run,
              "solution_c": solution_c_router_agent.run, "solution_d": solution_d_graph_agent.run}
RESULTS = HERE / "results"
REFUSALS = ("don't answer this", "could not find", "not in the index", "not indexed", "only read its abstract")


def main() -> None:
    args = sys.argv[1:]
    qset = "questions"
    if "--set" in args:  # e.g. --set fresh -> fresh.jsonl, results in results/fresh/
        qset = args[args.index("--set") + 1]
        del args[args.index("--set"):args.index("--set") + 2]
    picked = args or list(APPROACHES)
    global RESULTS
    RESULTS = HERE / "results" if qset == "questions" else HERE / "results" / qset
    questions = [json.loads(l) for l in (HERE / f"{qset}.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    RESULTS.mkdir(parents=True, exist_ok=True)
    rows = []
    for name in picked:
        tools.reset_live()  # every approach starts from the same 24 papers
        results = []
        for q in questions:
            try:
                r = APPROACHES[name](q["question"])
            except Exception as e:
                r = {"answer": f"ERROR: {e}", "references": [], "tokens": 0, "seconds": 0, "llm_calls": 0}
            cited = {ref["paper_id"] for ref in r["references"]}
            r["id"], r["type"] = q["id"], q["type"]
            r["paper_hit"] = bool(cited & set(q["expected_papers"])) if q["expected_papers"] else None
            r["says_not_found"] = any(s in r["answer"].lower() for s in REFUSALS)
            # share of the expected papers the answer cites (matters for "which papers ..." questions)
            r["recall"] = round(len(cited & set(q["expected_papers"])) / len(q["expected_papers"]), 2) if q["expected_papers"] else None
            r["extra"] = sorted(cited - set(q["expected_papers"]))
            results.append(r)
            print(f"{name:11} {q['id']:4} {q['type']:8} hit={r['paper_hit']!s:5} recall={r['recall']} {r['tokens']:6} tok {r['seconds']:6}s")
        (RESULTS / f"{name}.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    summarize()


def summarize() -> None:
    """Build results/summary.md from every results file, not only the ones just run."""
    rows = []
    for name in APPROACHES:
        f = RESULTS / f"{name}.json"
        if not f.exists():
            continue
        results = json.loads(f.read_text(encoding="utf-8"))
        for t in ("single", "compare", "new", "list", "all"):
            sub = [r for r in results if t == "all" or r["type"] == t]
            if not sub:
                continue
            rec = [r["recall"] for r in sub if r.get("recall") is not None]
            hits = [r["paper_hit"] for r in sub if r["paper_hit"] is not None]
            rows.append({"approach": name, "type": t, "n": len(sub),
                         "paper_hit": f"{sum(hits)}/{len(hits)}" if hits else "-",
                         "recall": f"{statistics.mean(rec):.0%}" if rec else "-",
                         "says_not_found": sum(r["says_not_found"] for r in sub),
                         "avg_tokens": round(statistics.mean(r["tokens"] for r in sub)),
                         "avg_seconds": round(statistics.mean(r["seconds"] for r in sub), 1)})
    lines = ["| approach | questions | n | paper hit | paper recall | says not found | avg tokens | avg seconds |",
             "|---|---|---|---|---|---|---|---|"]
    lines += [f"| {r['approach']} | {r['type']} | {r['n']} | {r['paper_hit']} | {r['recall']} | {r['says_not_found']} | "
              f"{r['avg_tokens']} | {r['avg_seconds']} |" for r in rows]
    (RESULTS / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
