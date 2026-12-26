"""The agent: a LangGraph loop that decides where to look.

    think → act → grade → (weak, once) rewrite → observe → think … → settle

Limits are enforced here, not requested in the prompt. Every tool call counts against the budget, whether it
came from the model, from a batch of parallel calls, or from the automatic rewrite.
"""

import json
import operator
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

from . import prompts
from .answer import ANSWER_SCHEMA, render
from .baseline import settle
from .llm import LLM, LLMError, LLMNotConfigured, Reply, ToolCall
from .models import Answer
from .tools import SEARCHES, TOOLS, Toolbox, ToolOutput, ToolSession
from .trace import Trace


@dataclass
class Run:
    """What one question carries through the graph."""

    question: str
    system: str
    box: Toolbox
    session: ToolSession
    llm: LLM
    trace: Trace

    @property
    def calls_left(self) -> int:
        return self.box.settings.max_tool_calls - self.trace.tool_calls

    def must_finish(self) -> str:
        """Why no more looking is allowed, or "" if it is."""
        s = self.box.settings
        if self.calls_left <= 0:
            return "tool budget used"
        if self.trace.worked >= s.deadline_s:
            return "time limit reached"
        if self.trace.usage.cost_usd > s.max_cost_usd:
            return "cost limit reached"
        return ""


class State(TypedDict):
    messages: Annotated[list[dict[str, Any]], operator.add]  # append-only: keeps the prompt cache valid
    reply: Reply | None
    outputs: list[tuple[ToolCall, ToolOutput]]
    rewrite: tuple[int, str] | None  # which of the outputs to search again, and the new query
    rewritten: bool
    answer: Answer | None


def think(state: State, runtime: Runtime[Run]) -> dict[str, Any]:
    run = runtime.context
    stop = run.must_finish()
    with run.trace.step("model", "decide" if not stop else "answer", stop_reason=stop) as s:
        reply = run.llm.call(
            system=run.system,
            messages=state["messages"],
            schema=ANSWER_SCHEMA,
            tools=TOOLS,
            effort=run.box.settings.answer_effort,
            allow_tools=not stop,
        )
        s.usage = reply.usage
        s.output = (
            {"tool_calls": [{"name": c.name, "input": c.input} for c in reply.tool_calls]}
            if reply.tool_calls
            else {"answer": reply.text}
        ) | {"notes": reply.notes}
    if reply.tool_calls:
        return {"reply": reply, "messages": [{"role": "assistant", "content": reply.content}]}
    return {"reply": reply}


def act(state: State, runtime: Runtime[Run]) -> dict[str, Any]:
    run, reply = runtime.context, state["reply"]
    assert reply is not None
    return {"outputs": [(call, _use(run, call)) for call in reply.tool_calls], "rewrite": None}


def _use(run: Run, call: ToolCall) -> ToolOutput:
    if stop := run.must_finish():
        return ToolOutput(f"Not run: {stop}.", is_error=True)
    with run.trace.step("tool", call.name, **call.input) as s:
        try:
            out = run.session.run(call.name, call.input)
        except Exception as e:  # one broken tool or paper must not cost the reader the whole answer
            out = ToolOutput(f"{call.name} failed ({type(e).__name__}). Try another way to find this.", is_error=True)
        s.output = out.summary()
        s.error = out.text[:300] if out.is_error else ""
    run.trace.record.evidence = list(run.session.evidence.passages.values())
    return out


def grade(state: State, runtime: Runtime[Run]) -> dict[str, Any]:
    run = runtime.context
    searches = [(i, c, o) for i, (c, o) in enumerate(state["outputs"]) if c.name in SEARCHES and not o.is_error]
    shown = "\n\n".join(
        f"Search {n}: {c.name}({c.input['query']!r})\n{render(o.passages) or 'Nothing found.'}"
        for n, (_, c, o) in enumerate(searches, 1)
    )
    try:
        with run.trace.step("grade", "judge results", searches=[c.input["query"] for _, c, _ in searches]) as s:
            reply = run.llm.call(
                system=prompts.GRADE,
                schema=prompts.GRADE_SCHEMA,
                effort=run.box.settings.helper_effort,
                messages=[{"role": "user", "content": f"{shown}\n\nQuestion: {run.question}"}],
            )
            s.usage = reply.usage
            verdict = json.loads(reply.text)
            if not isinstance(verdict, dict):
                return {}
            s.output = verdict
    except LLMNotConfigured:
        raise
    except (LLMError, ValueError):
        return {}  # grading is an improvement, not a requirement: carry on with what was found
    n, query = verdict.get("search", 0), str(verdict.get("query", "")).strip()
    if verdict.get("verdict") != "weak" or not query or type(n) is not int or not 1 <= n <= len(searches):
        return {}
    return {"rewrite": (searches[n - 1][0], query)}


def rewrite(state: State, runtime: Runtime[Run]) -> dict[str, Any]:
    run = runtime.context
    assert state["rewrite"] is not None
    i, query = state["rewrite"]
    outputs = list(state["outputs"])
    call, first = outputs[i]
    second = _use(run, ToolCall(call.id, call.name, {"query": query}))
    text = f"{first.text}\n\nThese results looked weak, so the search was repeated as {query!r}:\n{second.text}"
    outputs[i] = (call, ToolOutput(text, first.passages + second.passages))
    return {"outputs": outputs, "rewritten": True, "rewrite": None}


def observe(state: State, runtime: Runtime[Run]) -> dict[str, Any]:
    run = runtime.context
    stop = run.must_finish()
    status = (
        f"No more tool calls ({stop}). Answer now from the passages you have."
        if stop
        else f"Tool calls left: {run.calls_left}."
    )
    results = [
        {"type": "tool_result", "tool_use_id": call.id, "content": out.text, "is_error": out.is_error}
        for call, out in state["outputs"]
    ]
    results[-1]["content"] = f"{results[-1]['content']}\n\n{status}"
    return {"messages": [{"role": "user", "content": results}], "outputs": []}


def finish(state: State, runtime: Runtime[Run]) -> dict[str, Any]:
    run, reply = runtime.context, state["reply"]
    assert reply is not None
    return {
        "answer": settle(
            reply,
            run.session.evidence,
            run.llm,
            run.trace,
            system=run.system,
            tools=TOOLS,
            messages=state["messages"],
            effort=run.box.settings.answer_effort,
        )
    }


def _after_think(state: State) -> Literal["act", "finish"]:
    return "act" if state["reply"] and state["reply"].tool_calls else "finish"


def _after_act(state: State, runtime: Runtime[Run]) -> Literal["grade", "observe"]:
    """Grading costs a call to the model, so it happens only when a weak verdict could still change something."""
    searched = any(c.name in SEARCHES and not o.is_error for c, o in state["outputs"])
    return "grade" if searched and not state["rewritten"] and not runtime.context.must_finish() else "observe"


def _after_grade(state: State, runtime: Runtime[Run]) -> Literal["rewrite", "observe"]:
    return "rewrite" if state["rewrite"] and not runtime.context.must_finish() else "observe"


def _build() -> Any:
    g = StateGraph(State, context_schema=Run)
    for node in (think, act, grade, rewrite, observe, finish):
        g.add_node(node.__name__, node)
    g.add_edge(START, "think")
    g.add_conditional_edges("think", _after_think)
    g.add_conditional_edges("act", _after_act)
    g.add_conditional_edges("grade", _after_grade)
    g.add_edge("rewrite", "observe")
    g.add_edge("observe", "think")
    g.add_edge("finish", END)
    return g.compile()


GRAPH = _build()


def answer(
    question: str, box: Toolbox, llm: LLM, trace: Trace, system: str, session: ToolSession | None = None
) -> Answer:
    """Pass a session that already holds evidence to continue from it instead of searching again."""
    run = Run(question, system, box, session or box.session(question), llm, trace)
    opening = question
    if found := list(run.session.evidence.passages.values()):
        opening += (
            f"\n\nA first search, for the question itself, returned these passages. They did not settle it.\n"
            f"{render(found)}\n\nTool calls left: {run.calls_left}."
        )
    start: State = {
        "messages": [{"role": "user", "content": opening}],
        "reply": None,
        "outputs": [],
        "rewrite": None,
        "rewritten": False,
        "answer": None,
    }
    # At most budget + 1 rounds of five nodes; LangGraph's own limit is a second safety net.
    final = GRAPH.invoke(start, context=run, config={"recursion_limit": 5 * (box.settings.max_tool_calls + 2)})
    return final["answer"]
