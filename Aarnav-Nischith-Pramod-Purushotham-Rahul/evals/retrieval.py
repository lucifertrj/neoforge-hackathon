"""Ablation without a model: dense, BM25 or hybrid search on the same questions.

    python -m evals.retrieval

"Paper" means a passage from every needed paper is in the top k. "Fact" is stricter: the
passages also contain the facts the answer needs. Questions about new papers are left out.
"""
from __future__ import annotations

import json

from cite_scout.config import ROOT, Settings
from cite_scout.index import Retriever, make_embedder

from .common import RESULTS, load_questions, score_facts
from .report import pct, table


def main() -> None:
    s = Settings()
    embedder = make_embedder(s)
    retriever = Retriever.from_settings(s, embedder)
    questions = [q for name in ("main", "heldout") for q in load_questions(name)
                 if q["kind"] in ("single", "compare")]
    rows = []
    for mode in ("dense", "bm25", "hybrid"):
        for k in (5, 10):
            paper, fact = [], []
            for q in questions:
                chunks = retriever.search(q["question"], k, mode=mode)
                paper.append(float(set(q["papers"]) <= {c.paper_id for c in chunks}))
                fact.append(float(score_facts(q, " ".join(c.text for c in chunks), False)))
            rows.append([mode, str(k), pct(paper), pct(fact)])
    text = table(["Search", "k", "Paper", "Fact"], rows)
    (ROOT / "docs" / "retrieval.md").write_text(
        f"# Retrieval ablation\n\nWritten by `python -m evals.retrieval` with {embedder.name}.\n\n"
        f"{text}\n", encoding="utf-8")
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "retrieval.json").write_text(json.dumps(rows))
    print(text)


if __name__ == "__main__":
    main()
