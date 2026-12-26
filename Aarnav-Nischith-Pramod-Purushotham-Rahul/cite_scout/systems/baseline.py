"""Baseline: one dense search, one cited answer."""
from ..context import Context, number_chunks
from ..models import Answer


def answer(question: str, ctx: Context) -> Answer:
    chunks = ctx.search(question, ctx.s.top_k, mode="dense")
    result = ctx.write_answer(question, number_chunks(chunks))
    result.route = "plain"
    return result
