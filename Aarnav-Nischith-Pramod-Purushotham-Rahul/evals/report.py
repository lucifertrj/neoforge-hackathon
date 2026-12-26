"""Turn a run into tables, a failure list and a sheet for scoring by hand.

    python -m evals.report --run first

Writes docs/results.md, fills the results block in README.md and creates
evals/results/<run>/scores.csv. Put 0, 1 or 2 in its human_score column and run this
again: the tables then show your score beside the automatic one.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter, defaultdict
from statistics import mean, median

from cite_scout.config import ROOT
from cite_scout.systems import LABELS

from .common import GRAPH_GOLD, RESULTS, SETS, broken_rules, load_questions, score_facts, score_set

KINDS = {"main": ["single", "compare", "new", "missing"], "heldout": ["single", "compare", "new", "missing"]}
MARK = re.compile(r"(<!-- results:start -->).*?(<!-- results:end -->)", re.DOTALL)


def pct(values: list[float]) -> str:
    return f"{100 * mean(values):.0f}% ({len(values)})" if values else "-"


def table(head: list[str], rows: list[list[str]]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
                     + ["| " + " | ".join(r) + " |" for r in rows])


def score(q: dict, r: dict, gold: dict) -> float | None:
    if r["error"]:
        return 0.0  # also when it "refused", because the refusal came from the error
    if q["kind"] != "graph":
        return float(score_facts(q, r["answer"], r["refused"]))
    entry = gold.get(q["id"])
    if not entry or entry["answer"] is None:
        return None  # no independent answer exists, so it is left unscored
    if r["refused"]:
        return 0.0
    return score_set(set(r["named_papers"]) - set(entry["unknown_papers"]), set(entry["answer"]))


def diagnose(q: dict, r: dict) -> str:
    if r["error"]:
        return f"crashed: {r['error']}"
    if q["kind"] == "missing":
        return "answered a question that has no answer"
    if q["kind"] == "graph":
        return "wrong set of papers"
    unseen = set(q["papers"]) - set(r["seen_papers"])
    if unseen:
        return f"retrieval: never saw {', '.join(sorted(unseen))}"
    text = " ".join(e["text"] for e in r["evidence"])
    if not score_facts(q, text, False):
        return "retrieval: right paper, but the fact was not in the passages"
    return "generation: refused although the fact was there" if r["refused"] else \
        "generation: the fact was there but is missing from the answer"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", default="latest")
    run = parser.parse_args().run
    folder = RESULTS / run
    info = json.loads((folder / "run.json").read_text())
    gold = json.loads(GRAPH_GOLD.read_text()) if GRAPH_GOLD.exists() else {}

    sheet_path = folder / "scores.csv"
    human: dict[tuple[str, str], str] = {}
    if sheet_path.exists():
        with open(sheet_path, newline="", encoding="utf-8") as f:
            human = {(r["id"], r["system"]): r["human_score"].strip() for r in csv.DictReader(f)}

    results: dict[str, dict[str, list[tuple[dict, dict, float | None]]]] = defaultdict(dict)
    sheet = []
    for name in SETS:
        for system in LABELS:
            rows = []
            for q in load_questions(name):
                path = folder / name / system / f"{q['id']}.json"
                if path.exists():
                    r = json.loads(path.read_text(encoding="utf-8"))
                    rows.append((q, r, score(q, r, gold)))
                    sheet.append({"id": q["id"], "system": system, "kind": q["kind"],
                                  "human_score": human.get((q["id"], system), ""),
                                  "auto_score": rows[-1][2], "question": q["question"],
                                  "answer": r["answer"], "cited_papers": " ".join(r["cited_papers"])})
            if rows:
                results[name][system] = rows
    if not sheet:
        raise SystemExit(f"No results in {folder}")
    with open(sheet_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(sheet[0]))
        writer.writeheader()
        writer.writerows(sheet)

    out = [f"Run `{run}`: {info['model']} with {info['embedder']}, {info['papers']} papers, "
           f"{info['chunks']} chunks, commit `{info['commit'] or 'none'}`. "
           "Question counts are in brackets."]
    for name in ("main", "heldout"):
        if name not in results:
            continue
        rows = []
        for system, items in results[name].items():
            by_kind = [pct([s for q, _, s in items if q["kind"] == k]) for k in KINDS[name]]
            graded = [int(human[(q["id"], system)]) / 2 for q, _, _ in items
                      if human.get((q["id"], system), "") in ("0", "1", "2")]
            answered = [(q, r) for q, r, _ in items if q["papers"] and not r["refused"] and not r["error"]]
            rows.append([LABELS[system], pct([s for *_, s in items]), *by_kind, pct(graded),
                         pct([float(set(q["papers"]) <= set(r["cited_papers"])) for q, r in answered]),
                         *cost(items)])
        out += [f"\n### {'Main test set' if name == 'main' else 'Held-out test set'}\n",
                table(["System", "Facts found", *(k.capitalize() for k in KINDS[name]), "Human score",
                       "Cites the right papers", "Tokens", "Median s", "Errors"], rows)]
    if "graph" in results:
        rows = []
        for system, items in results["graph"].items():
            scored = [s for *_, s in items if s is not None]
            rows.append([LABELS[system], pct(scored), pct([float(s == 1) for s in scored]), *cost(items)])
        out += ["\n### Citation graph test set\n",
                table(["System", "Mean F1", "Exactly right", "Tokens", "Median s", "Errors"], rows)]
        if not gold:
            out.append("\nUnscored: run `python -m evals.build_graph_gold` first.")
    audits = {}
    for system in LABELS:
        records = [r for n in ("main", "heldout") for _, r, _ in results.get(n, {}).get(system, [])]
        if records:
            audits[system] = {"answers": sum(not r["error"] and not r["refused"] for r in records),
                              "broken": dict(Counter(b for r in records for b in broken_rules(r)))}
    rules = ["cites evidence that does not exist", "answers without a citation",
             "states a number its sources do not contain"]
    if audits:
        out += ["\n### Broken answer rules (main and held-out)\n",
                table(["System", "Answers given", *(x.capitalize() for x in rules)],
                      [[LABELS[k], str(v["answers"]), *(str(v["broken"].get(x, 0)) for x in rules)]
                       for k, v in audits.items()])]
    (folder / "summary.json").write_text(json.dumps(
        {"info": info, "audits": audits, "rules": rules,
         "sets": {n: {k: {"score": [s for *_, s in items], "kind": [q["kind"] for q, *_ in items],
                          "tokens": [r["tokens"] for _, r, _ in items],
                          "seconds": [round(r["seconds"] - r["network_seconds"], 2) for _, r, _ in items],
                          "errors": sum(bool(r["error"]) for _, r, _ in items),
                          "reasons": Counter(diagnose(q, r).split(":")[0] for q, r, s in items
                                             if s is not None and s < 1)}
                      for k, items in v.items()} for n, v in results.items()}}, indent=1))
    out.append("\n\"Facts found\" checks that the required facts appear in the answer, or that a "
               "question with no answer was refused. It does not judge the prose. Tokens are the mean "
               "per question. Median seconds leave out time spent waiting on arXiv.")
    summary = "\n".join(out)

    failures = ["\n\n## Every failure\n"]
    for name, systems in results.items():
        for system, items in systems.items():
            bad = [(q, r) for q, r, s in items if s is not None and s < 1]
            if bad:
                failures.append(f"\n**{name}, {LABELS[system]}** ({len(bad)} of {len(items)})\n")
                failures += [f"- `{q['id']}` {q['question']} *{diagnose(q, r)}*" for q, r in bad]
    (ROOT / "docs" / "results.md").write_text(
        "# Measured results\n\nWritten by `python -m evals.report`. Do not edit by hand.\n\n"
        + summary + "\n".join(failures) + "\n", encoding="utf-8")
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    readme.write_text(MARK.sub(lambda m: f"{m[1]}\n{summary}\n{m[2]}", text), encoding="utf-8")
    print(summary, f"\n\nWrote docs/results.md, README.md and {sheet_path}")


def cost(items: list) -> list[str]:
    records = [r for _, r, _ in items]
    return [f"{mean(r['tokens'] for r in records):.0f}",
            f"{median(r['seconds'] - r['network_seconds'] for r in records):.1f}",
            str(sum(bool(r["error"]) for r in records))]


if __name__ == "__main__":
    main()
