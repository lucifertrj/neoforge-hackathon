"""Citation graph over the library, built and queried in plain code (no LLM).

"Which papers cite both X and Y?" needs a set intersection across every reference
list. Top-k chunk search cannot promise that it saw every list. A graph can.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .library import find_papers, squash
from .models import Answer, Evidence, Paper, ParsedPaper


@dataclass
class GraphQuery:
    op: str
    args: list[str]


class CitationGraph:
    def __init__(self, papers: list[Paper], cites: dict[str, dict[str, str]]) -> None:
        self.papers = {p.paper_id: p for p in papers}
        self.cites = cites  # citing id -> {cited id: the reference text that proves it}

    @property
    def edge_count(self) -> int:
        return sum(len(v) for v in self.cites.values())

    @classmethod
    def build(cls, papers: list[Paper], parsed: list[ParsedPaper]) -> "CitationGraph":
        cites: dict[str, dict[str, str]] = {}
        for doc in parsed:
            cites[doc.paper_id] = {}
            flat, where = _flatten(doc.references)
            for target in papers:
                if target.paper_id == doc.paper_id:
                    continue
                keys = [squash(t) for t in [target.title, *target.alt_titles]] + [squash(target.paper_id)]
                at = next(((flat.find(k), len(k)) for k in keys if k and k in flat), None)
                if at:
                    start, end = where[at[0]], where[at[0] + at[1] - 1]
                    cites[doc.paper_id][target.paper_id] = \
                        doc.references[max(0, start - 80): end + 40].strip()
        return cls(papers, cites)

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.cites, indent=1), encoding="utf-8")

    @classmethod
    def load(cls, papers: list[Paper], path: Path) -> "CitationGraph":
        return cls(papers, json.loads(path.read_text(encoding="utf-8")))

    def run(self, q: GraphQuery) -> list[str]:
        return run_query(q, {k: set(v) for k, v in self.cites.items()})

    def answer(self, q: GraphQuery) -> Answer:
        found = self.run(q)
        evidence: list[Evidence] = []
        lines = []
        for pid in found:
            numbers = []
            for citing, cited in self._proof(q, pid):
                snippet = self.cites.get(citing, {}).get(cited)
                if snippet:
                    p = self.papers[citing]
                    evidence.append(Evidence(len(evidence) + 1, citing, p.title, "References", snippet))
                    numbers.append(f"[{len(evidence)}]")
            lines.append(f"- {self.papers[pid].title} ({pid}) {''.join(numbers)}".rstrip())
        scope = f"Within the {len(self.papers)} papers in the library"
        text = f"{scope}, {len(found)} match:\n" + "\n".join(lines) if found else \
            f"{scope}, no paper matches. This comes from their reference lists."
        return Answer(text, evidence, route="graph")

    def _proof(self, q: GraphQuery, pid: str) -> list[tuple[str, str]]:
        """The citation links that show why `pid` is in the answer."""
        if q.op == "cites_all":
            return [(pid, a) for a in q.args]
        if q.op == "cites_not":
            return [(pid, q.args[0])]
        if q.op == "cited_by_all":
            return [(a, pid) for a in q.args]
        if q.op == "cited_by_not":
            return [(q.args[0], pid)]
        if q.op == "two_hop":
            middle = next(m for m in self.cites[pid] if q.args[0] in self.cites.get(m, {}))
            return [(pid, middle), (middle, q.args[0])]
        return [(c, pid) for c in sorted(self.cites) if pid in self.cites[c]]


def _flatten(text: str) -> tuple[str, list[int]]:
    """Squash the text, remembering where each kept character came from."""
    where = [i for i, c in enumerate(text) if c.isascii() and c.isalnum()]
    return "".join(text[i].lower() for i in where), where


def run_query(q: GraphQuery, out: dict[str, set[str]]) -> list[str]:
    """Answer a query from {citing: {cited}}. The gold builder uses this too, on other data."""
    a = q.args
    ids = set(out) | {c for cited in out.values() for c in cited}
    if q.op == "cites_all":
        hits = {p for p in ids if all(x in out.get(p, ()) for x in a)}
    elif q.op == "cites_not":
        hits = {p for p in ids if a[0] in out.get(p, ()) and a[1] not in out.get(p, ())}
    elif q.op == "cited_by_all":
        hits = set.intersection(*(set(out.get(x, ())) for x in a))
    elif q.op == "cited_by_not":
        hits = set(out.get(a[0], ())) - set(out.get(a[1], ()))
    elif q.op == "two_hop":
        middle = {m for m in ids if a[0] in out.get(m, ())}
        hits = {p for p in ids if set(out.get(p, ())) & middle}
    elif q.op == "most_cited":
        counts = Counter(c for cited in out.values() for c in cited)
        hits = {p for p, n in counts.items() if n == max(counts.values())}
    else:
        raise ValueError(f"unknown graph query {q.op!r}")
    return sorted(hits - (set(a) if q.op in ("cites_all", "cites_not", "two_hop") else set()))


CITE_WORD = re.compile(r"\b(cit(e|es|ed|ing|ations?)|reference lists?|bibliograph(y|ies))\b", re.I)


def parse_query(question: str, papers: list[Paper]) -> GraphQuery | None:
    """Turn a citation question into a query, or None so another lane can take it."""
    if not CITE_WORD.search(question):
        return None
    if re.search(r"\bmost[- ](often |frequently )?cited\b", question, re.I):
        return GraphQuery("most_cited", [])
    named = find_papers(question, papers)
    if not named:
        return None
    ids = [p.paper_id for _, p in named]
    q = question.lower()
    first, last = named[0][0], named[-1][0]
    negated = re.search(r"\bbut (not|do not|don't|does not)\b|\bnot cite\b|\bwithout citing\b", q)
    if re.search(r"\bcites? (a|any|some) papers? (that|which) cites?\b", q):
        return GraphQuery("two_hop", ids[:1]) if len(ids) == 1 else None
    if re.search(r"\bcited by\b", q[:first + 1]) or re.search(r"\bcites?\b", q[last:]):
        # "cited by X and Y", "papers does X cite", "X cites that Y does not cite"
        if negated:
            return GraphQuery("cited_by_not", ids) if len(ids) == 2 else None
        return GraphQuery("cited_by_all", ids)
    if re.search(r"\b(cites?|citing|contain|contains|include|includes)\b", q[:first + 1]):
        if negated:
            return GraphQuery("cites_not", ids) if len(ids) == 2 else None
        return GraphQuery("cites_all", ids)
    return None
