"""Solution C: a router picks the cheapest lane, and code checks the answer.

Lanes:
  scoped  one library paper is named -> hybrid search inside it
  compare several papers are named   -> hybrid search inside each, so none is crowded out
  fetch   a named paper is missing   -> download it, index it for this question, then search
  open    no paper is named          -> hybrid search over the whole library
"""
from __future__ import annotations

import re

from ..arxiv_client import ArxivError
from ..context import Context, number_chunks
from ..guardrails import check_answer
from ..library import find_papers
from ..llm import parse_json
from ..models import Answer, Chunk
from ..prompts import ROUTE

# Names such as QLoRA, SWE-bench or M3-Embedding: mixed capitals, digits or an acronym with a tail.
NAME = re.compile(r"\b(?:[A-Za-z]*[a-z][A-Z]\w*|[A-Z]{2,}[a-z]+\w*|[A-Z][\w]*\d\w*)(?:-\w+)*\b"
                  r"|\b[A-Z][A-Za-z]*-(?:[a-z]+-)*[A-Za-z]+\b|\b\w+-bench\b")
# Datasets, models and terms that look like paper names but need no paper of their own.
COMMON = {"humaneval", "hotpotqa", "triviaqa", "alfworld", "webshop", "imagenet", "gpt-3", "gpt-4",
          "chatgpt", "llama", "llms", "bm25", "github", "openai", "pagerank", "musique", "arxiv"}


def unknown_names(question: str, known_spans: list[str]) -> list[str]:
    known = " ".join(known_spans).lower()
    return [n for n in dict.fromkeys(m.group(0) for m in NAME.finditer(question))
            if n.lower() not in COMMON and n.lower() not in known]


def plan(question: str, ctx: Context) -> tuple[list[str], list[dict[str, str]]]:
    """(library paper ids to read, papers to look up on arXiv)."""
    named = [p for _, p in find_papers(question, ctx.papers)]
    aliases = [a for p in named for a in p.aliases]
    unknown = unknown_names(question, aliases)
    if named and not unknown:  # rules are enough, so no model call is spent
        ctx.trace.add("route", by="rules", library=[p.paper_id for p in named])
        return [p.paper_id for p in named], []
    reply = ctx.chat("route", [{"role": "system", "content": ROUTE},
                               {"role": "user", "content": question}], json_mode=True)
    missing: list[dict[str, str]] = []
    listed = parse_json(reply.text).get("papers")
    for item in listed if isinstance(listed, list) else []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        # The model may only name what the question names. Code decides what is missing.
        if not name or name.lower() not in question.lower() or name.lower() in COMMON:
            continue
        if not find_papers(name, ctx.papers) and not any(name.lower() in a.lower() for a in aliases):
            missing.append({"name": name, "search": str(item.get("search") or "")})
    for name in unknown:  # the model overlooked a name that the rules saw
        if not any(name.lower() in m["name"].lower() or m["name"].lower() in name.lower() for m in missing):
            missing.append({"name": name, "search": ""})
    ctx.trace.add("route", by="model", library=[p.paper_id for p in named], missing=missing)
    return [p.paper_id for p in named], missing[:2]


def fetch_missing(missing: list[dict[str, str]], ctx: Context) -> tuple[list[str], list[str]]:
    """(ids fetched, names not found)."""
    fetched, lost = [], []
    for item in missing:
        try:
            paper = ctx.arxiv.find_named(item["name"], item["search"])
        except ArxivError as e:
            ctx.trace.add("arxiv_lookup", name=item["name"], error=str(e))
            paper = None
        if paper is None:
            lost.append(item["name"])
            continue
        ctx.trace.add("arxiv_lookup", name=item["name"], found=f"{paper.paper_id} {paper.title}")
        if not any(p.paper_id == paper.paper_id for p in ctx.papers):
            ctx.fetch_paper(paper)
        fetched.append(paper.paper_id)
    return fetched, lost


def answer(question: str, ctx: Context, guard: bool = True) -> Answer:
    library, missing = plan(question, ctx)
    fetched, lost = fetch_missing(missing, ctx)
    targets = list(dict.fromkeys(library + fetched))
    if lost and not targets:
        if any(t["step"] == "arxiv_lookup" and "error" in t for t in ctx.trace.steps):
            return Answer(f"NOT_FOUND: arXiv could not be reached to look up {', '.join(lost)}.",
                          [], refused=True, route="fetch")
        return Answer(f"NOT_FOUND: no paper called {', '.join(lost)} is in the library or on arXiv.",
                      [], refused=True, route="fetch")
    chunks: list[Chunk] = []
    if len(targets) > 1:
        route = "compare"
        for pid in targets[:4]:
            chunks += ctx.search(question, 3, mode="hybrid", paper_ids=[pid])
    elif targets:
        route = "scoped"
        chunks = ctx.search(question, ctx.s.top_k, mode="hybrid", paper_ids=targets)
    else:
        route = "open"
        chunks = ctx.search(question, ctx.s.top_k, mode="hybrid")
    if fetched:
        route = "fetch"
    note = f"\n\nNo paper called {', '.join(lost)} could be found. Say so." if lost else ""
    if guard:
        result = guarded_answer(question, chunks, ctx, note)
    else:
        result = ctx.write_answer(question, number_chunks(chunks), note)
    result.route = route
    return result


def answer_unchecked(question: str, ctx: Context) -> Answer:
    """Solution C with its checks removed, to measure what they are worth."""
    return answer(question, ctx, guard=False)


def guarded_answer(question: str, chunks: list[Chunk], ctx: Context, note: str = "") -> Answer:
    """Write, check in code, and allow one retry before refusing."""
    evidence = number_chunks(chunks)
    for attempt in range(2):
        result = ctx.write_answer(question, evidence, note)
        if result.refused:
            return result
        check = check_answer(result.text, evidence, question)
        ctx.trace.add("guardrail", attempt=attempt + 1, dropped=check.dropped)
        if check.text:
            result.text = check.text
            result.invalid_citations = []
            return result
        note += ("\n\nThe last answer was rejected: " + "; ".join(d["why"] for d in check.dropped)
                 + ". Cite evidence numbers and use only numbers found in the evidence.")
    return Answer("NOT_FOUND: no answer passed the citation and number checks.", evidence, refused=True)
