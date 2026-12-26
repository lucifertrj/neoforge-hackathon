"""Build the citation answer key from Semantic Scholar, not from our own graph.

    python -m evals.build_graph_gold

Scoring Solution D against a key made from its own graph would always give 100%.
Semantic Scholar reads references separately, so disagreements show real errors. Its lists
have gaps as well. Papers with no list there are recorded and left out of the scoring.
"""
from __future__ import annotations

import json
import time

import requests

from cite_scout.config import Settings
from cite_scout.graph import GraphQuery, run_query
from cite_scout.library import load_library, squash
from cite_scout.models import Paper

from .common import GRAPH_GOLD, load_questions

URL = "https://api.semanticscholar.org/graph/v1/paper/batch"


def fetch(papers: list[Paper], tries: int = 6) -> list[dict | None]:
    for attempt in range(tries):
        r = requests.post(URL, params={"fields": "title,references.title,references.externalIds"},
                          json={"ids": [f"ARXIV:{p.paper_id}" for p in papers]}, timeout=90)
        if r.ok:
            return r.json()
        if r.status_code != 429 and r.status_code < 500:
            break
        time.sleep(5 * 2 ** attempt)
    raise SystemExit(f"Semantic Scholar answered HTTP {r.status_code}. Try again later.")


def build(papers: list[Paper], records: list[dict | None], questions: list[dict]) -> dict:
    by_key = {squash(t): p.paper_id for p in papers for t in [p.title, *p.alt_titles]}
    ids = {p.paper_id for p in papers}
    out: dict[str, set[str]] = {}
    unknown = []
    for paper, record in zip(papers, records):
        references = (record or {}).get("references") or []
        if not references:
            unknown.append(paper.paper_id)
            continue
        cited = set()
        for ref in references:
            arxiv_id = (ref.get("externalIds") or {}).get("ArXiv")
            hit = arxiv_id if arxiv_id in ids else by_key.get(squash(ref.get("title") or ""))
            if hit and hit != paper.paper_id:
                cited.add(hit)
        out[paper.paper_id] = cited
    gold = {}
    for q in questions:
        needs_list = q["op"] in ("cited_by_all", "cited_by_not") and set(q["args"]) & set(unknown)
        answer = None if needs_list else run_query(GraphQuery(q["op"], q["args"]), out)
        gold[q["id"]] = {"answer": answer, "unknown_papers": unknown}
    return gold


def main() -> None:
    papers = load_library(Settings())
    gold = build(papers, fetch(papers), load_questions("graph"))
    GRAPH_GOLD.write_text(json.dumps(gold, indent=1), encoding="utf-8")
    skipped = [k for k, v in gold.items() if v["answer"] is None]
    unknown = next(iter(gold.values()))["unknown_papers"]
    print(f"Wrote {GRAPH_GOLD.name}. No reference list for: {unknown or 'none'}. Unscored: {skipped or 'none'}.")


if __name__ == "__main__":
    main()
