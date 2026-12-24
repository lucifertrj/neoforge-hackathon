"""Solution A: corrective RAG, a fixed workflow (not an agent).

The code decides the steps; the LLM only grades and writes:
  1. retrieve 8 passages
  2. the LLM marks which passages are relevant
  3. if fewer than 2 are relevant, the LLM rewrites the query once and we retrieve again
  4. answer from the relevant passages only
  5. if nothing relevant is left, or the answer says the papers don't cover it,
     search arXiv and suggest papers to add

    python -m paperscout.solution_a_corrective "your question"
"""
from __future__ import annotations

import re
import sys
import time

from . import index
from .baseline import answer_from, show
from .llm import Usage, chat
from .tools import search_arxiv
from .library import topic

GRADE = """Question: {q}

Passages:
{p}

Which passages contain information that helps answer the question?
Reply with the passage numbers only, comma separated, or NONE."""

REWRITE = """The search query "{q}" found few useful passages in a collection of research papers about {TOPIC}.
Write ONE better search query: use the technical terms a paper would use. Reply with the query only."""


def grade(question: str, chunks: list[dict], usage: Usage) -> list[dict]:
    passages = "\n\n".join(f"[{i}] ({c['paper_id']}, {c['section']}) {c['text'][:700]}" for i, c in enumerate(chunks, 1))
    reply = chat([{"role": "user", "content": GRADE.format(q=question, p=passages)}], usage).content or ""
    keep = {int(n) for n in re.findall(r"\d+", reply)}
    return [c for i, c in enumerate(chunks, 1) if i in keep]


def run(question: str) -> dict:
    t0, usage, steps = time.time(), Usage(), []
    query = question
    chunks = index.search(query, 8)
    relevant = grade(question, chunks, usage)
    steps.append({"step": "retrieve+grade", "query": query, "retrieved": len(chunks), "relevant": len(relevant)})

    if len(relevant) < 2:
        query = (chat([{"role": "user", "content": REWRITE.format(q=question, TOPIC=topic())}], usage).content or question).strip().strip('"')
        seen = {c["chunk_id"] for c in relevant}
        more = [c for c in index.search(query, 8) if c["chunk_id"] not in seen]
        relevant += grade(question, more, usage)
        steps.append({"step": "rewrite+retrieve+grade", "query": query, "relevant": len(relevant)})

    out = answer_from(question, relevant[:6], usage) if relevant else None
    if out is None or "don't answer this" in out["answer"].lower():
        found = search_arxiv(question, 5)
        steps.append({"step": "search_arxiv", "results": len(found)})
        out = {"answer": "The indexed papers don't answer this. Papers on arXiv that may: "
                         + "; ".join(f"{p['title']} ({p['paper_id']})" for p in found),
               "references": [{"n": i, "paper_id": p["paper_id"], "title": p["title"], "section": "abstract (not indexed)",
                               "url": p["url"]} for i, p in enumerate(found, 1)]}
    return {"approach": "solution_a_corrective", "question": question, **out, "steps": steps,
            "llm_calls": usage.calls, "tokens": usage.tokens, "seconds": round(time.time() - t0, 1)}


if __name__ == "__main__":
    r = run(" ".join(sys.argv[1:]) or "How do LLM agents decide what to store in long-term memory?")
    for s in r["steps"]:
        print("  step:", s)
    show(r)
