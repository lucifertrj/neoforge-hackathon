"""Sends easy questions to plain RAG and the rest to the agent."""

import json

from . import agent, baseline, prompts
from .llm import LLM, LLMError, LLMNotConfigured
from .models import Answer
from .tools import Toolbox
from .trace import Trace


def classify(question: str, box: Toolbox, llm: LLM, trace: Trace) -> tuple[str, str]:
    """("simple" or "complex", why). Falls back to "complex", the route that can handle anything."""
    try:
        with trace.step("route", "classify") as s:
            reply = llm.call(
                system=prompts.route(list(box.papers.values())),
                schema=prompts.ROUTE_SCHEMA,
                messages=[{"role": "user", "content": question}],
                effort=box.settings.helper_effort,
            )
            s.usage = reply.usage
            route = json.loads(reply.text)
            if not isinstance(route, dict) or route.get("route") not in ("simple", "complex"):
                raise ValueError("invalid route")
            if not isinstance(route.get("reason"), str):
                raise ValueError("invalid routing reason")
            s.output = route
            return s.output["route"], s.output["reason"]
    except LLMNotConfigured:
        raise
    except (LLMError, ValueError, KeyError):
        return "complex", "routing failed; using full search"


def answer(question: str, box: Toolbox, llm: LLM, trace: Trace, system: str) -> tuple[Answer, str, str]:
    """Returns the answer, which answerer gave it, and why."""
    route, reason = classify(question, box, llm, trace)
    session = box.session(question)
    if route == "simple":
        quick = baseline.answer(question, box, llm, trace, session)
        if quick.status == "answered":
            return quick, "rag", reason
        reason = f"plain RAG came back {quick.status}, so the agent took over"
    return agent.answer(question, box, llm, trace, system, session), "agent", reason
