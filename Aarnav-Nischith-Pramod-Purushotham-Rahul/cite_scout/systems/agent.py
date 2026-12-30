"""Solution B: the model picks its own tools, up to the case study's cap of five calls."""
from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

from ..context import Context, finish, format_evidence
from ..models import Answer, Evidence
from ..prompts import AGENT

MAX_SECTION_CHARS = 6000


def _tool(name: str, description: str, **params: str) -> dict[str, Any]:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "required": list(params),
                       "properties": {k: {"type": "string", "description": v} for k, v in params.items()}}}}


TOOLS = [
    _tool("search_index", "Search passages in the local paper library.", query="what to look for"),
    _tool("read_section", "Read one section of a library paper.",
          paper_id="arXiv id, for example 2005.11401", section="section name, for example Introduction"),
    _tool("search_arxiv", "Search arXiv for papers outside the library. Returns abstracts.",
          query="title words or topic"),
]


class Toolbox:
    """Runs tools and numbers whatever they return, so it can be cited."""

    def __init__(self, ctx: Context) -> None:
        self.ctx = ctx
        self.evidence: list[Evidence] = []

    def _add(self, paper_id: str, title: str, section: str, text: str) -> Evidence:
        for e in self.evidence:  # the same passage keeps its number
            if (e.paper_id, e.section, e.text) == (paper_id, section, text):
                return e
        self.evidence.append(Evidence(len(self.evidence) + 1, paper_id, title, section, text))
        return self.evidence[-1]

    def run(self, name: str, args: dict[str, Any]) -> str:
        known = {"search_index": self.search_index, "read_section": self.read_section,
                 "search_arxiv": self.search_arxiv}
        if name not in known:
            return f"Error: no tool called {name}."
        try:
            return known[name](**{k: str(v) for k, v in args.items()})
        except TypeError:
            return f"Error: wrong arguments for {name}: {sorted(args)}."

    def search_index(self, query: str) -> str:
        chunks = self.ctx.search(query, self.ctx.s.top_k, mode="dense")
        return format_evidence([self._add(c.paper_id, c.title, c.section, c.text) for c in chunks])

    def read_section(self, paper_id: str, section: str) -> str:
        doc = self.ctx.document(paper_id.strip())
        if not doc:
            return f"Error: {paper_id} is not in the library."
        def score(title: str) -> float:
            if section.lower() in title.lower():
                return 1.0
            return SequenceMatcher(None, section.lower(), title.lower()).ratio()
        best = max(doc.sections, key=lambda s: score(s.title))
        if score(best.title) < 0.5:
            return "Error: no such section. Sections: " + "; ".join(s.title for s in doc.sections)
        return format_evidence([self._add(doc.paper_id, doc.title, best.title, best.text[:MAX_SECTION_CHARS])])

    def search_arxiv(self, query: str) -> str:
        found = [p for p in self.ctx.arxiv_search(query, 3) if p.abstract]
        if not found:
            return "No results."
        return format_evidence([self._add(p.paper_id, p.title, "Abstract (arXiv)", p.abstract) for p in found])


def answer(question: str, ctx: Context) -> Answer:
    box = Toolbox(ctx)
    library = "\n".join(f"- {p.paper_id}: {p.title}" for p in ctx.papers)
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": AGENT.format(max_calls=ctx.s.max_tool_calls, library=library)},
        {"role": "user", "content": question}]
    used: list[str] = []
    text = ""
    while True:
        budget_left = len(used) < ctx.s.max_tool_calls
        reply = ctx.chat("agent", messages, tools=TOOLS if budget_left else None)
        if not reply.tool_calls or not budget_left:
            text = reply.text
            break
        messages.append(reply.raw_message)
        for call in reply.tool_calls:
            if len(used) >= ctx.s.max_tool_calls:
                output = "Error: the tool budget is used up."
            else:
                used.append(call.name)
                output = box.run(call.name, call.arguments)
                ctx.trace.add("tool", name=call.name, arguments=call.arguments, output=output[:1500])
            messages.append(ctx.llm.tool_message(call, output))
        if len(used) >= ctx.s.max_tool_calls:
            messages.append({"role": "user", "content": "No tool calls are left. Give your final answer now."})
    result = finish(text, box.evidence)
    result.route = " > ".join(used) or "no tools"
    return result
