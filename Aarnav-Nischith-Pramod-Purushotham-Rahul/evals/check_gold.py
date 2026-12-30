"""Check the answer key: every expected fact must appear in the text of a paper it is about.

    python -m evals.check_gold

It downloads the papers behind the "new" questions too. A miss means either the key is
wrong or the PDF was parsed badly. Read the paper and fix the cause before running evals.
"""
from __future__ import annotations

from cite_scout.arxiv_client import ArxivClient, ArxivError
from cite_scout.config import Settings
from cite_scout.library import parse_cached

from .common import contains, load_questions


def main() -> int:
    s = Settings()
    arxiv = ArxivClient(s)
    questions = [q for name in ("main", "heldout") for q in load_questions(name) if q["papers"]]
    papers = {p.paper_id: p for p in arxiv.by_ids(sorted({i for q in questions for i in q["papers"]}))}
    texts: dict[str, str] = {}
    problems = 0
    for q in questions:
        for pid in q["papers"]:
            if pid not in texts:
                try:
                    doc = parse_cached(s, arxiv, papers[pid])
                    texts[pid] = papers[pid].abstract + " " + " ".join(x.text for x in doc.sections)
                except (KeyError, ArxivError, ValueError, RuntimeError) as e:
                    print(f"{q['id']}: could not read {pid}: {e!r}")
                    texts[pid] = ""
        text = " ".join(texts[p] for p in q["papers"])
        for group in q["must"]:
            if not any(contains(text, fact) for fact in group):
                problems += 1
                print(f"{q['id']}: none of {group} found in {q['papers']}")
    print(f"Checked {len(questions)} questions, {problems} problem(s).")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
