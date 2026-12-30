"""Solution A: a fixed corrective workflow.

search -> grade -> (rewrite once) -> (arXiv fallback) -> answer -> self-check -> (retry once)

It keeps the baseline's dense search, so any difference comes from the workflow.
"""
from __future__ import annotations

from ..context import Context, format_evidence, number_chunks
from ..llm import parse_json
from ..models import Answer, Chunk
from ..prompts import GRADE, REWRITE, VERIFY

ENOUGH = 2  # fewer relevant passages than this counts as a weak search


def grade(question: str, chunks: list[Chunk], ctx: Context) -> list[Chunk]:
    if not chunks:
        return []
    reply = ctx.chat("grade", [
        {"role": "system", "content": GRADE},
        {"role": "user", "content": f"Question: {question}\n\n{format_evidence(number_chunks(chunks))}"},
    ], json_mode=True)
    picked = parse_json(reply.text).get("relevant")
    if not isinstance(picked, list):
        return chunks  # unreadable grade: keep everything instead of losing evidence
    keep = {int(n) for n in picked if str(n).isdigit()}
    return [c for i, c in enumerate(chunks, 1) if i in keep]


def answer(question: str, ctx: Context) -> Answer:
    route = "local"
    good = grade(question, ctx.search(question, ctx.s.top_k, mode="dense"), ctx)
    if len(good) < ENOUGH:
        reply = ctx.chat("rewrite", [{"role": "system", "content": REWRITE},
                                     {"role": "user", "content": question}], json_mode=True)
        query = str(parse_json(reply.text).get("query") or question)
        route = "rewritten"
        seen = {c.chunk_id for c in good}
        fresh = [c for c in ctx.search(query, ctx.s.top_k, mode="dense") if c.chunk_id not in seen]
        good += grade(question, fresh, ctx)
        if not good:
            route = "arxiv"
            for paper in ctx.arxiv_search(query, 2):
                ctx.fetch_paper(paper)
            if ctx.fetched:
                good = ctx.search(question, ctx.s.top_k, mode="dense", paper_ids=list(ctx.fetched))

    evidence = number_chunks(good)
    result = ctx.write_answer(question, evidence)
    if not result.refused:
        verdict = verify(question, result, ctx)
        if verdict.get("supported") is False:
            note = f"\n\nA reviewer rejected the last answer: {verdict.get('problem', '')}. Fix it."
            result = ctx.write_answer(question, evidence, note)
            if not result.refused and verify(question, result, ctx).get("supported") is False:
                result = Answer("NOT_FOUND: no answer passed the self-check.", evidence, refused=True)
    result.route = route
    return result


def verify(question: str, result: Answer, ctx: Context) -> dict:
    reply = ctx.chat("verify", [
        {"role": "system", "content": VERIFY},
        {"role": "user", "content": f"Question: {question}\n\nAnswer: {result.text}\n\n"
                                    f"Evidence:\n{format_evidence(result.evidence)}"},
    ], json_mode=True)
    return parse_json(reply.text)
