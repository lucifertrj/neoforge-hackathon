"""Solution D: Solution C plus a lane that answers citation questions from the graph."""
from ..context import Context
from ..graph import parse_query
from ..models import Answer
from . import guarded


def answer(question: str, ctx: Context) -> Answer:
    query = parse_query(question, ctx.papers) if ctx.graph else None
    if query is None:
        return guarded.answer(question, ctx)
    ctx.trace.add("route", by="graph rules", op=query.op, args=query.args)
    return ctx.graph.answer(query)
