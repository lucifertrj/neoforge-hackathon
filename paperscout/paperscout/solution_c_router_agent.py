"""Solution C: a router in front of a guarded agent. Built from what the first run of A and B showed.

1. Router (code, no LLM call): find the papers the question names.
     - one indexed paper, or none  -> "single": plain RAG with hybrid search (1 LLM call; plain RAG was
                                      already the best and cheapest on these questions)
     - two or more indexed papers  -> "compare": agent
     - a paper that is not indexed -> "new": agent
2. Agent (LLM chooses tools): search_index, read_section, find_paper, find_on_arxiv, add_paper.
   Up to 5 tool calls (the case study's cap).
3. Guards (code, not the prompt):
     - a comparison may not be answered before the agent has read from EACH named paper
     - a question about a missing paper may not be answered before that paper has been added and read
   When the agent tries to answer early, it is told what is missing. If it still skips it, the code fetches
   it and hands it over, so the answer always rests on both sides.
4. Citation check: citations of papers the agent never saw are dropped and counted.

    python -m paperscout.solution_c_router_agent "How do EvoMemBench and Evo-Memory differ in how they evaluate memory?"
"""
from __future__ import annotations

import json
import re
import sys
import time

from . import tools
from .baseline import answer_from, show
from .llm import Usage, chat
from .library import topic

MAX_TOOL_CALLS = 5  # the case study: "Cap the loop at 5 tool calls"
NAME_TOKEN = re.compile(r"\b[A-Z][A-Za-z0-9]*[A-Z0-9\-][A-Za-z0-9\-]*[A-Za-z0-9]\b")
NAMED_PHRASE = re.compile(r"\b(?:the|original)\s+((?:[A-Z][\w\-]*\s+){0,3}[A-Z][\w\-]*|[a-z][a-z\- ]{2,40}?)"
                          r"\s+(?:paper|benchmark|attack|framework|method|survey)\b")
NOT_NAMES = {"LLM", "LLMs", "RAG", "MINJA"}  # MINJA is an attack studied inside an indexed paper, not a paper


def route(question: str) -> dict:
    """Which papers does the question name, and which kind of question is it?"""
    indexed, external, phrases = {}, [], [m.strip() for m in NAMED_PHRASE.findall(question)]
    tokens = [t for t in NAME_TOKEN.findall(question) if t not in NOT_NAMES]
    for name in phrases + tokens:
        hits = tools.find_paper(name)
        if hits:
            indexed.setdefault(hits[0]["paper_id"], name)
        elif name[:1].isupper():  # "the best method" may describe an indexed paper, but is never a missing one
            external.append((name, name in phrases))
    # A bare unknown name (e.g. a method mentioned inside an indexed paper) only counts when no indexed paper is named.
    external = [n for n, from_phrase in external if from_phrase or not indexed]
    external = [n for n in dict.fromkeys(external) if not any(n in other and n != other for other in external)]
    if external:
        kind = "new"
    elif len(indexed) >= 2:
        kind = "compare"
    else:
        kind = "single"
    return {"kind": kind, "indexed": indexed, "external": external}


SYSTEM = """You are a research assistant for a collection of papers about {TOPIC}.
Tools:
- search_index(query, paper_id?): passages from indexed papers; give paper_id to search inside one paper.
- read_section(paper_id, section): a whole section of an indexed paper.
- find_paper(name): which indexed paper a name refers to.
- find_on_arxiv(name): find a paper that is NOT indexed, by its name.
- add_paper(arxiv_id): download and index that paper, so you can search and read it.
At most 5 tool calls. Read from EVERY paper the question is about before answering.

Answer rules:
- Use only what the tools returned. Cite each claim as (paper_id, section), e.g. (2507.22925, 3.1 Memory Storage).
- Never describe paper X using what paper Y says about X when you can read X itself.
- If the tools did not give you the answer, say "I could not find this in the papers."
- At most 8 sentences."""

TOOLS = [
    {"type": "function", "function": {"name": "search_index", "description": "Search indexed papers (optionally inside one paper).",
     "parameters": {"type": "object", "properties": {"query": {"type": "string"},
                                                     "paper_id": {"type": "string", "description": "optional arXiv id"}},
                    "required": ["query"]}}},
    {"type": "function", "function": {"name": "read_section", "description": "Read one whole section of an indexed paper.",
     "parameters": {"type": "object", "properties": {"paper_id": {"type": "string"}, "section": {"type": "string"}},
                    "required": ["paper_id", "section"]}}},
    {"type": "function", "function": {"name": "find_paper", "description": "Which indexed paper a name refers to.",
     "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}},
    {"type": "function", "function": {"name": "find_on_arxiv", "description": "Find a paper that is not indexed, by name.",
     "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}},
    {"type": "function", "function": {"name": "add_paper", "description": "Download and index an arXiv paper by id.",
     "parameters": {"type": "object", "properties": {"arxiv_id": {"type": "string"}}, "required": ["arxiv_id"]}}},
]


def call_tool(name: str, args: dict):
    if name == "search_index":
        pid = args.get("paper_id") or None
        return [{**h, "text": h["text"][:900]} for h in tools.search_index_hybrid(args.get("query", ""), pid)]
    if name == "read_section":
        return tools.read_section(str(args.get("paper_id", "")), args.get("section", ""))
    if name == "find_paper":
        return tools.find_paper(args.get("name", ""))
    if name == "find_on_arxiv":
        return tools.find_on_arxiv(args.get("name", ""))
    if name == "add_paper":
        return tools.add_paper(str(args.get("arxiv_id", "")))
    return {"error": f"unknown tool {name}"}


def papers_in(result) -> set[str]:
    """Paper ids whose CONTENT a tool result shows (not ids merely listed, like arXiv search hits)."""
    if isinstance(result, list):
        return {r["paper_id"] for r in result if isinstance(r, dict) and "text" in r}
    if isinstance(result, dict) and "text" in result:
        return {result["paper_id"]}
    return set()


def run_single(question: str, r: dict, usage: Usage) -> dict:
    pid = next(iter(r["indexed"]), None)
    chunks = tools.index.hybrid_search(question, 5)
    if pid:  # the named paper's best passages first, then the best overall
        own = tools.index.hybrid_search(question, 3, paper_id=pid)
        seen = {c["chunk_id"] for c in own}
        chunks = own + [c for c in chunks if c["chunk_id"] not in seen][:2]
    return {**answer_from(question, chunks, usage), "trace": [{"step": "plain RAG (hybrid)", "paper": pid}]}


def run_agent(question: str, r: dict, usage: Usage) -> dict:
    lines = [f"- {name} -> {pid} (indexed)" for pid, name in r["indexed"].items()]
    lines += [f"- {name} -> NOT indexed: use find_on_arxiv, then add_paper" for name in r["external"]]
    messages = [{"role": "system", "content": SYSTEM.replace("{TOPIC}", topic())},
                {"role": "user", "content": question + "\n\nPapers named in the question:\n" + "\n".join(lines)}]
    trace, seen, calls, nudges, forced = [], set(), 0, 0, 0
    added: list[str] = []

    def missing() -> list[str]:
        need = [f"read from {pid} ({name})" for pid, name in r["indexed"].items() if pid not in seen]
        if r["external"] and not any(pid in seen for pid in added):
            need.append(f"add and read the paper {r['external'][0]} (find_on_arxiv, then add_paper, then search_index with its paper_id)")
        return need

    def force(step: str):
        """The agent skipped a required read twice: fetch it in code and hand it over."""
        nonlocal forced
        forced += 1
        for pid, name in r["indexed"].items():
            if pid not in seen:
                res = call_tool("search_index", {"query": question, "paper_id": pid})
                seen.update(papers_in(res))
                trace.append({"step": f"forced {step}", "tool": "search_index", "args": {"paper_id": pid}})
                messages.append({"role": "user", "content": f"Passages from {pid} ({name}):\n{json.dumps(res)[:6000]}"})
        if r["external"] and not any(pid in seen for pid in added):
            hits = tools.find_on_arxiv(r["external"][0], 3)
            if hits:
                added_res = tools.add_paper(hits[0]["paper_id"])
                added.append(hits[0]["paper_id"])
                res = call_tool("search_index", {"query": question, "paper_id": hits[0]["paper_id"]})
                seen.update(papers_in(res))
                trace.append({"step": f"forced {step}", "tool": "add_paper", "args": {"arxiv_id": hits[0]["paper_id"]},
                              "result": added_res.get("status", added_res.get("error"))})
                messages.append({"role": "user", "content": f"Passages from {hits[0]['paper_id']} ({hits[0]['title']}):\n"
                                                            f"{json.dumps(res)[:6000]}"})

    final = ""
    while True:
        allow = calls < MAX_TOOL_CALLS
        msg = chat(messages, usage, tools=TOOLS if allow else None)
        tcalls = msg.tool_calls or []
        if not tcalls:
            need = missing()
            if need and nudges < 2 and allow:
                nudges += 1
                trace.append({"step": "guard", "missing": need})
                messages.append({"role": "assistant", "content": msg.content or ""})
                messages.append({"role": "user", "content": "Not yet. Before answering you must still: " + "; ".join(need)})
                continue
            if need and forced == 0:
                force("after guard")
                messages.append({"role": "user", "content": "Now answer the question, citing (paper_id, section)."})
                msg = chat(messages, usage)
            final = (msg.content or "").strip()
            break
        messages.append({"role": "assistant", "content": msg.content or "",
                         "tool_calls": [{"id": c.id, "type": "function",
                                         "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                        for c in tcalls]})
        for c in tcalls:
            if calls >= MAX_TOOL_CALLS:
                res, args = {"error": "tool call limit reached"}, {}
            else:
                calls += 1
                try:
                    args = json.loads(c.function.arguments or "{}")
                    res = call_tool(c.function.name, args)
                except Exception as e:
                    args, res = {}, {"error": str(e)}
            if c.function.name == "add_paper" and isinstance(res, dict) and "paper_id" in res:
                added.append(res["paper_id"])
            seen.update(papers_in(res))
            trace.append({"step": calls, "tool": c.function.name, "args": args, "result": _summary(res)})
            messages.append({"role": "tool", "tool_call_id": c.id, "content": json.dumps(res)[:12000]})

    # Citation check: keep only papers whose content the agent actually saw.
    cited = list(dict.fromkeys(re.findall(r"\((\d{4}\.\d{4,5})", final)))
    kept = [pid for pid in cited if pid in seen]
    everything = tools.all_papers()
    refs = [{"n": i, "paper_id": pid, "title": everything.get(pid, {}).get("title", ""), "section": "",
             "url": f"https://arxiv.org/abs/{pid}"} for i, pid in enumerate(kept, 1)]
    return {"answer": final, "references": refs, "trace": trace, "tool_calls": calls, "nudges": nudges,
            "forced": forced, "dropped_citations": [pid for pid in cited if pid not in seen]}


def _summary(res) -> str:
    if isinstance(res, list):
        return "; ".join(f"{x.get('paper_id')} / {x.get('section', x.get('title', ''))[:45]}" for x in res if isinstance(x, dict))[:300]
    if isinstance(res, dict):
        return str({k: v for k, v in res.items() if k != "text"})[:300]
    return str(res)[:300]


def run(question: str) -> dict:
    t0, usage = time.time(), Usage()
    r = route(question)
    out = run_single(question, r, usage) if r["kind"] == "single" else run_agent(question, r, usage)
    return {"approach": "solution_c_router_agent", "question": question, "route": r, **out,
            "llm_calls": usage.calls, "tokens": usage.tokens, "seconds": round(time.time() - t0, 1)}


if __name__ == "__main__":
    res = run(" ".join(sys.argv[1:]) or "How do EvoMemBench and Evo-Memory differ in the way they evaluate agent memory?")
    print("route:", res["route"])
    for s in res["trace"]:
        print("  ", s)
    show(res)
    if res.get("dropped_citations"):
        print("dropped citations (paper never read):", res["dropped_citations"])
