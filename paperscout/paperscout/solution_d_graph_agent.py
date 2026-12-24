"""Solution D: an agentic graph RAG. The agent finds WHERE something lives in a knowledge graph of the papers,
then reads only those passages. Built for literature-review questions that span many papers
("which papers evaluate on LoCoMo?", "which papers that use LoCoMo also compare against MemGPT?").

Loop:
1. Locate (code, deterministic): every name in the question is looked up in the graph (paperscout/graph.py).
   A name that is a node gives its papers. A name that is not gives feedback: close node names, and the papers
   a passage search points to.
2. Agent (LLM chooses): graph_lookup, graph_neighbors, graph_evidence, plus search_index, read_section,
   find_on_arxiv and add_paper from Solution C. A paper added while answering becomes part of the graph.
   Up to 5 tool calls (the case study's cap).
3. Guards (code), as in Solution C, plus one: a "which papers ..." question may not be answered before the
   agent has listed the graph neighbors of the thing it asks about.
4. Citation check: citations of papers the agent never saw are dropped.

    python -m paperscout.solution_d_graph_agent "Which papers in the collection evaluate on LoCoMo?"
"""
from __future__ import annotations

import json
import re
import sys
import time

from . import graph, tools
from .baseline import show
from .llm import Usage, chat
from .solution_c_router_agent import TOOLS as C_TOOLS
from .solution_c_router_agent import _summary, call_tool as c_call_tool, route
from .library import topic

MAX_TOOL_CALLS = 5  # the case study: "Cap the loop at 5 tool calls"
LIST_Q = re.compile(r"^\s*(which|what|list|name)\b.*\b(papers|works|studies|methods|benchmarks)\b", re.I)

SYSTEM = """You are a research assistant for a collection of papers about {TOPIC}.
The collection is also a knowledge graph: papers are linked to the benchmarks, methods, datasets and models they
mention, and to the other papers they name. Use the graph to find which papers discuss something, then
read those passages.
Tools:
- graph_lookup(name): is this a node? Which papers mention it? If not found, it suggests names to try next.
- graph_neighbors(name): papers that mention an entity (with the sentence that does), or what a paper mentions.
- graph_evidence(name, paper_id?, query?): the passages where a paper discusses an entity.
- search_index(query, paper_id?): ordinary passage search, for things that are not names.
- read_section(paper_id, section), find_on_arxiv(name), add_paper(arxiv_id): as before.
At most 5 tool calls. If a lookup fails, use its suggestions and try again.

Answer rules:
- Use only what the tools returned. Cite each claim as (paper_id, section).
- For "which papers" questions, list every paper the graph returned, one line each: the paper, then what it does
  with the thing asked about.
- If the tools did not give you the answer, say "I could not find this in the papers."
- At most 12 sentences or list lines."""

TOOLS = [
    {"type": "function", "function": {"name": "graph_lookup", "description": "Find a name in the knowledge graph.",
     "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}},
    {"type": "function", "function": {"name": "graph_neighbors",
     "description": "Papers that mention an entity, or what a paper mentions and which papers it names.",
     "parameters": {"type": "object", "properties": {"name": {"type": "string", "description": "entity name or arXiv id"}},
                    "required": ["name"]}}},
    {"type": "function", "function": {"name": "graph_evidence", "description": "Passages where papers discuss an entity.",
     "parameters": {"type": "object", "properties": {"name": {"type": "string"}, "paper_id": {"type": "string"},
                                                     "query": {"type": "string"}}, "required": ["name"]}}},
] + [t for t in C_TOOLS if t["function"]["name"] != "find_paper"]


def call_tool(name: str, args: dict):
    if name == "graph_lookup":
        return graph.lookup(args.get("name", ""))
    if name == "graph_neighbors":
        return graph.neighbors(args.get("name", ""))
    if name == "graph_evidence":
        return graph.evidence(args.get("name", ""), args.get("paper_id") or None, args.get("query", ""))
    return c_call_tool(name, args)


def seen_in(res) -> set[str]:
    """Paper ids whose content (not just id) a tool result shows."""
    if isinstance(res, dict) and isinstance(res.get("papers"), list):
        return {p["paper_id"] for p in res["papers"] if "text" in p}
    if isinstance(res, list):
        return {r["paper_id"] for r in res if isinstance(r, dict) and "text" in r}
    if isinstance(res, dict) and "text" in res:
        return {res["paper_id"]}
    return set()


def locate(question: str, r: dict) -> list[tuple[str, dict]]:
    """Step 1, in code: look up every name the question uses."""
    names = list(r["indexed"].values()) + r["external"]
    names += [t for t in graph.NAME.findall(question) if graph._is_name(t)]
    out, done = [], set()
    for n in names:
        if graph.norm(n) not in done:
            done.add(graph.norm(n))
            out.append((n, graph.lookup(n)))
    return out


def run(question: str) -> dict:
    """The full system: "which papers ..." questions go to the graph agent, everything else to Solution C.

    Measured: the graph agent alone got 9/12 on the original questions (Solution C: 12/12) at about twice the tokens,
    but 6/6 with 100% paper recall on many-paper questions, where Solution C got 0/6. So each goes where it wins."""
    if not LIST_Q.search(question):
        from . import solution_c_router_agent
        out = solution_c_router_agent.run(question)
        return {**out, "approach": "solution_d_graph_agent", "lane": "solution C (not a many-paper question)"}
    return {**run_graph(question), "lane": "graph agent"}


def run_graph(question: str) -> dict:
    t0, usage = time.time(), Usage()
    r = route(question)
    located = locate(question, r)
    is_list = bool(LIST_Q.search(question))
    if is_list:
        # "Which papers use LoCoMo?" asks about OUR papers: LoCoMo is a node to list, not a paper to download.
        # A question about LoCoMo itself still fetches the LoCoMo paper (as in Solution C).
        in_graph = {graph.norm(n) for n, res in located if res.get("found")}
        r = {**r, "external": [n for n in r["external"] if graph.norm(n) not in in_graph]}
    list_targets = [n for n, res in located if res.get("found") and res.get("type") == "entity"]

    lines = []
    for n, res in located:
        if res.get("found") and res.get("type") == "entity":
            lines.append(f"- {n}: graph node, mentioned in {res['n_papers']} papers: "
                         + ", ".join(pid for pid, _ in res["mentioned_in"][:15]))
        elif res.get("found"):
            pid = res.get("paper_id") or res.get("is_indexed_paper")
            lines.append(f"- {n}: indexed paper {pid} ({tools.all_papers().get(pid, {}).get('title', '')})")
        else:
            lines.append(f"- {n}: NOT in the graph. Did you mean {res['did_you_mean']}? Passage search points to "
                         f"{res['passage_search_points_to']}. If it is a paper that is not indexed: find_on_arxiv, add_paper.")
    intersect = None
    if is_list and len(list_targets) >= 2 and re.search(r"\b(both|all of|and also|together)\b", question, re.I):
        # Set arithmetic is the graph's job, not the LLM's.
        g = graph.load()
        sets = [set(g["entities"][graph.norm(n)]["papers"]) for n in list_targets]
        common = sorted(set.intersection(*sets))
        lines.append(f"- Papers that mention ALL of {list_targets} (computed from the graph): {common}. "
                     f"List only these.")
        intersect = {"step": "intersect", "targets": list_targets, "papers": common}
    messages = [{"role": "system", "content": SYSTEM.replace("{TOPIC}", topic())},
                {"role": "user", "content": question + "\n\nWhat the graph says about the names in the question:\n"
                                            + ("\n".join(lines) or "- (no names found; use search_index)")}]

    trace = [{"step": "locate", "names": {n: res.get("node") or res.get("paper_id") or "not found" for n, res in located}}]
    if intersect:
        trace.append(intersect)
    seen, calls, nudges, forced = set(), 0, 0, 0
    added: list[str] = []
    listed: set[str] = set()

    def missing() -> list[str]:
        need = [f"read from {pid} ({name})" for pid, name in r["indexed"].items() if pid not in seen]
        if r["external"] and not any(pid in seen for pid in added):
            need.append(f"add and read the paper {r['external'][0]} (find_on_arxiv, then add_paper, then search_index)")
        if is_list:
            need += [f"call graph_neighbors('{t}') to get every paper that mentions it" for t in list_targets
                     if graph.norm(t) not in listed]
        return need

    def force():
        nonlocal forced
        forced += 1
        for t in list_targets:
            if graph.norm(t) not in listed:
                res = graph.neighbors(t)
                listed.add(graph.norm(t))
                seen.update(seen_in(res))
                trace.append({"step": "forced", "tool": "graph_neighbors", "args": {"name": t}})
                messages.append({"role": "user", "content": f"graph_neighbors({t}):\n{json.dumps(res)[:7000]}"})
        for pid, name in r["indexed"].items():
            if pid not in seen:
                res = c_call_tool("search_index", {"query": question, "paper_id": pid})
                seen.update(seen_in(res))
                trace.append({"step": "forced", "tool": "search_index", "args": {"paper_id": pid}})
                messages.append({"role": "user", "content": f"Passages from {pid} ({name}):\n{json.dumps(res)[:5000]}"})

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
                force()
                messages.append({"role": "user", "content": "Now answer the question, citing (paper_id, section)."})
                msg = chat(messages, usage)
            final = (msg.content or "").strip()
            if is_list and listed and len(set(re.findall(r"\d{4}\.\d{4,5}", final))) < 2:
                # The list was fetched but not written out: ask once, plainly.
                trace.append({"step": "ask for the list"})
                messages.append({"role": "assistant", "content": final})
                messages.append({"role": "user", "content": "Write the answer as a list: one line for EVERY paper that "
                                 "graph_neighbors returned, as '- <title> (paper_id, section): <what it does with "
                                 "the thing asked about, from its sentence>'."})
                final = (chat(messages, usage).content or "").strip()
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
            if c.function.name == "graph_neighbors":
                listed.add(graph.norm(args.get("name", "")))
            if c.function.name == "add_paper" and isinstance(res, dict) and "paper_id" in res:
                added.append(res["paper_id"])
            seen.update(seen_in(res))
            trace.append({"step": calls, "tool": c.function.name, "args": args, "result": _summary(res)})
            messages.append({"role": "tool", "tool_call_id": c.id, "content": json.dumps(res)[:12000]})

    cited = list(dict.fromkeys(re.findall(r"\(?(\d{4}\.\d{4,5})", final)))
    kept = [pid for pid in cited if pid in seen]
    everything = tools.all_papers()
    refs = [{"n": i, "paper_id": pid, "title": everything.get(pid, {}).get("title", ""), "section": "",
             "url": f"https://arxiv.org/abs/{pid}"} for i, pid in enumerate(kept, 1)]
    return {"approach": "solution_d_graph_agent", "question": question, "route": r, "answer": final,
            "references": refs, "trace": trace, "tool_calls": calls, "nudges": nudges, "forced": forced,
            "dropped_citations": [pid for pid in cited if pid not in seen],
            "llm_calls": usage.calls, "tokens": usage.tokens, "seconds": round(time.time() - t0, 1)}


if __name__ == "__main__":
    res = run(" ".join(sys.argv[1:]) or "Which papers in the collection evaluate on the LoCoMo benchmark?")
    for s in res["trace"]:
        print("  ", s)
    show(res)
    if res.get("dropped_citations"):
        print("dropped citations (paper never read):", res["dropped_citations"])
