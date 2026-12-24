"""Solution B: a tool-calling agent. The LLM decides which tool to use next.

Tools: search_index, read_section, search_arxiv (see tools.py).
The loop stops after 5 tool calls, and every step is saved to evals/traces/.

    python -m paperscout.solution_b_agent "your question"
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime

from . import tools
from .config import TRACE_DIR
from .llm import Usage, chat
from .library import topic

MAX_TOOL_CALLS = 5

SYSTEM = """You are a research assistant for a collection of papers about {TOPIC}.
You have tools:
- search_index(query): search passages in the indexed papers. Start here.
- read_section(paper_id, section): read a whole section of one indexed paper, when a passage is not enough
  (for example to compare how two papers evaluate something).
- search_arxiv(query): find papers that are NOT in the index. Use it only when the index has nothing useful.
You can make at most 5 tool calls in total. Then answer.

Answer rules:
- Use only what the tools returned. Cite each claim as (paper_id, section), e.g. (2310.08560, Evaluation).
- If a paper came from search_arxiv and is not indexed, say you only read its abstract.
- If nothing you found answers the question, say "I could not find this in the papers."
- At most 8 sentences."""

TOOLS = [
    {"type": "function", "function": {
        "name": "search_index", "description": "Search the indexed papers. Returns the 5 best passages with paper_id and section.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "read_section", "description": "Read one whole section of an indexed paper.",
        "parameters": {"type": "object", "properties": {
            "paper_id": {"type": "string", "description": "arXiv id, e.g. 2310.08560"},
            "section": {"type": "string", "description": "section name, e.g. Evaluation"}},
            "required": ["paper_id", "section"]}}},
    {"type": "function", "function": {
        "name": "search_arxiv", "description": "Search arXiv for papers that are not in the index. Returns titles and abstracts.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
]


def call_tool(name: str, args: dict):
    if name == "search_index":
        return [{**h, "text": h["text"][:900]} for h in tools.search_index(args.get("query", ""))]
    if name == "read_section":
        return tools.read_section(str(args.get("paper_id", "")), args.get("section", ""))
    if name == "search_arxiv":
        return tools.search_arxiv(args.get("query", ""))
    return {"error": f"unknown tool {name}"}


def run(question: str, save_trace: bool = True) -> dict:
    t0, usage, trace = time.time(), Usage(), []
    messages = [{"role": "system", "content": SYSTEM.replace("{TOPIC}", topic())}, {"role": "user", "content": question}]
    tool_calls = 0
    final = ""
    while True:
        allow_tools = tool_calls < MAX_TOOL_CALLS
        if not allow_tools:
            messages.append({"role": "user", "content": "You have used all your tool calls. Answer now from what you found."})
        msg = chat(messages, usage, tools=TOOLS if allow_tools else None)
        calls = msg.tool_calls or []
        if not calls:
            final = (msg.content or "").strip()
            trace.append({"step": "answer", "text": final})
            break
        messages.append({"role": "assistant", "content": msg.content or "",
                         "tool_calls": [{"id": c.id, "type": "function",
                                         "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                        for c in calls]})
        for c in calls:
            if tool_calls >= MAX_TOOL_CALLS:
                result = {"error": "tool call limit reached"}
                args = {}
            else:
                tool_calls += 1
                try:
                    args = json.loads(c.function.arguments or "{}")
                    result = call_tool(c.function.name, args)
                except Exception as e:  # a bad tool call should not crash the loop
                    args, result = {}, {"error": str(e)}
            trace.append({"step": tool_calls, "tool": c.function.name, "args": args,
                          "result_summary": summarize(result)})
            messages.append({"role": "tool", "tool_call_id": c.id, "content": json.dumps(result)[:12000]})

    cited = sorted(set(re.findall(r"\((\d{4}\.\d{4,5})", final)))
    refs = [{"n": i, "paper_id": pid, "title": tools.papers().get(pid, {}).get("title", "(not indexed)"),
             "section": "", "url": f"https://arxiv.org/abs/{pid}"} for i, pid in enumerate(cited, 1)]
    result = {"approach": "solution_b_agent", "question": question, "answer": final, "references": refs,
              "tool_calls": tool_calls, "trace": trace,
              "llm_calls": usage.calls, "tokens": usage.tokens, "seconds": round(time.time() - t0, 1)}
    if save_trace:
        TRACE_DIR.mkdir(parents=True, exist_ok=True)
        (TRACE_DIR / f"agent-{datetime.now():%Y%m%d-%H%M%S}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def summarize(result) -> str:
    if isinstance(result, list):
        return "; ".join(f"{r.get('paper_id')} / {r.get('section', r.get('title', ''))[:50]}" for r in result)
    if isinstance(result, dict) and "error" in result:
        return "ERROR: " + result["error"][:200]
    if isinstance(result, dict):
        return f"{result.get('paper_id')} / {result.get('section')} ({len(result.get('text', '').split())} words)"
    return str(result)[:200]


if __name__ == "__main__":
    from .baseline import show

    r = run(" ".join(sys.argv[1:]) or "How do LLM agents decide what to store in long-term memory?")
    for s in r["trace"][:-1]:
        print(f"  step {s['step']}: {s['tool']}({s['args']}) -> {s['result_summary'][:150]}")
    show(r)
