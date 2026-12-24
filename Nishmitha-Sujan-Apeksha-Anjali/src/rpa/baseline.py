"""Plain RAG: one retrieval, one answer. Also the repair step it shares with the agent."""

from typing import Any

from . import prompts
from .answer import ANSWER_SCHEMA, Evidence, check
from .llm import LLM, LLMError, LLMNotConfigured, Reply
from .models import Answer
from .tools import Toolbox, ToolSession
from .trace import Trace

_RANK = {"unsupported": 0, "partial": 1, "not_found": 1, "answered": 2}


def answer(question: str, box: Toolbox, llm: LLM, trace: Trace, session: ToolSession | None = None) -> Answer:
    session = session or box.session(question)
    with trace.step("tool", "search_index", query=question) as s:
        found = session.search_index(question)
        s.output = found.summary()
    trace.record.evidence = list(session.evidence.passages.values())
    messages: list[dict[str, Any]] = [{"role": "user", "content": f"{found.text}\n\nQuestion: {question}"}]
    effort = box.settings.answer_effort
    with trace.step("model", "answer") as s:
        reply = llm.call(system=prompts.RAG, messages=messages, schema=ANSWER_SCHEMA, effort=effort)
        s.usage, s.output = reply.usage, {"answer": reply.text, "notes": reply.notes}
    return settle(reply, session.evidence, llm, trace, system=prompts.RAG, messages=messages, effort=effort)


def settle(
    reply: Reply,
    evidence: Evidence,
    llm: LLM,
    trace: Trace,
    *,
    system: str,
    messages: list[dict[str, Any]],
    effort: str,
    tools: list[dict[str, Any]] | None = None,
) -> Answer:
    """Verifies the answer. If a citation fails, asks once for a corrected answer and keeps the better one."""
    with trace.step("verify", "check citations") as s:
        first, problems = check(reply.text, evidence)
        s.output = _verdict(first, problems)
    if not problems:
        return first
    follow_up = [
        *messages,
        {"role": "assistant", "content": reply.content},
        {"role": "user", "content": prompts.repair(problems)},
    ]
    try:
        with trace.step("repair", "fix citations", problems=problems) as s:
            fixed = llm.call(
                system=system, messages=follow_up, schema=ANSWER_SCHEMA, effort=effort, tools=tools, allow_tools=False
            )
            s.usage, s.output = fixed.usage, {"answer": fixed.text, "notes": fixed.notes}
    except LLMNotConfigured:
        raise
    except LLMError:
        return first  # it is already marked down for its citations, which is better than no answer
    with trace.step("verify", "check citations again") as s:
        second, problems = check(fixed.text, evidence)
        s.output = _verdict(second, problems)
    return second if _RANK[second.status] >= _RANK[first.status] else first


def _verdict(a: Answer, problems: list[str]) -> dict[str, Any]:
    return {
        "status": a.status,
        "verified": sum(c.verified for c in a.citations),
        "citations": len(a.citations),
        "problems": problems,
    }
