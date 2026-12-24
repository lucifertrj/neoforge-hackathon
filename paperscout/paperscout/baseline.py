"""Step 2: plain RAG. One retrieval, one answer, with references. This is the baseline.

    python -m paperscout.baseline "How do MemGPT and Generative Agents store memories?"
"""
from __future__ import annotations

import re
import sys
import time

from . import index
from .config import TOP_K
from .llm import Usage, chat

SYSTEM = """You answer questions about research papers using ONLY the numbered passages given.
Rules:
- Cite every claim with the passage number in square brackets, like [2] or [1][4].
- If the passages do not contain the answer, say exactly: "The indexed papers don't answer this."
  Do not use outside knowledge.
- Be concise: at most 6 sentences."""


def format_context(chunks: list[dict]) -> str:
    return "\n\n".join(
        f"[{i}] ({c['paper_id']}, \"{c['title']}\", section: {c['section']})\n{c['text']}"
        for i, c in enumerate(chunks, 1)
    )


def answer_from(question: str, chunks: list[dict], usage: Usage) -> dict:
    """Generate one answer from the given chunks, and list the references it cited."""
    msg = chat(
        [{"role": "system", "content": SYSTEM},
         {"role": "user", "content": f"Passages:\n\n{format_context(chunks)}\n\nQuestion: {question}"}],
        usage,
    )
    text = (msg.content or "").strip()
    cited = sorted({int(n) for n in re.findall(r"\[(\d+)\]", text) if 0 < int(n) <= len(chunks)})
    refs = [{"n": n, "paper_id": chunks[n - 1]["paper_id"], "title": chunks[n - 1]["title"],
             "section": chunks[n - 1]["section"], "url": chunks[n - 1]["url"]} for n in cited]
    return {"answer": text, "references": refs}


def run(question: str, k: int = TOP_K) -> dict:
    t0, usage = time.time(), Usage()
    chunks = index.search(question, k)
    out = answer_from(question, chunks, usage)
    return {"approach": "baseline", "question": question, **out,
            "retrieved": [{"paper_id": c["paper_id"], "section": c["section"], "score": c["score"]} for c in chunks],
            "llm_calls": usage.calls, "tokens": usage.tokens, "seconds": round(time.time() - t0, 1)}


def show(result: dict) -> None:
    print(result["answer"], "\n\nReferences:")
    for r in result["references"]:
        print(f"  [{r['n']}] {r['title']} ({r['paper_id']}), section \"{r['section']}\" {r['url']}")
    if not result["references"]:
        print("  (none cited)")
    print(f"\n{result['approach']}: {result['llm_calls']} LLM call(s), {result['tokens']} tokens, {result['seconds']}s")


if __name__ == "__main__":
    show(run(" ".join(sys.argv[1:]) or "How do LLM agents decide what to store in long-term memory?"))
