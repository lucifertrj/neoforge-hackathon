"""Extractive answers from the indexed papers. No provider calls or generated claims."""

import json
import re

from .answer import Evidence, check
from .embed import tokens
from .models import Answer, Chunk
from .tools import Toolbox, ToolOutput
from .trace import Trace


def answer(question: str, box: Toolbox, trace: Trace) -> Answer:
    evidence = Evidence()
    named = []
    remaining = question
    for paper in sorted(box.papers.values(), key=lambda p: -len(p.short)):
        if not paper.short:
            continue
        pattern = rf"(?<!\w)(?:{re.escape(paper.short)}|{re.escape(paper.paper_id)})(?!\w)"
        remaining, count = re.subn(pattern, " ", remaining, flags=re.I)
        if count:
            named.append(paper)
    terms = set(tokens(remaining)) - {"compare", "differ", "difference", "explain", "summarize", "about", "use"}
    quotes: dict[str, str] = {}
    with trace.step("tool", "search_index", query=question) as step:
        if named:
            groups = [
                [c for c in box.library.get(p).chunks if c.searchable] for p in named[:5] if box.library.parsed(p)
            ]
        else:
            groups = [box.index.search(question, box.settings.top_k, box.settings.retrieval_mode)] if terms else []
        for chunks in groups:
            for chunk, quote in _rank(chunks, terms, bool(named))[:4]:
                quotes[chunk.chunk_id] = quote
                evidence.add(chunk, "index")
        trace.record.evidence = list(evidence.passages.values())
        step.output = ToolOutput("No matching passages.", trace.record.evidence).summary()

    with trace.step("verify", "check citations") as step:
        lines: list[str] = []
        citations = []
        seen: set[str] = set()
        per_paper: dict[str, int] = {}
        for passage in trace.record.evidence:
            c = passage.chunk
            if per_paper.get(c.paper_id, 0) >= (1 if len(named) > 1 else 3):
                continue
            quote = quotes[c.chunk_id]
            if quote in seen:
                continue
            seen.add(quote)
            number = len(lines) + 1
            per_paper[c.paper_id] = per_paper.get(c.paper_id, 0) + 1
            meta = box.papers.get(c.paper_id)
            label = meta.short if meta and meta.short else c.title
            display = quote.replace("[", "(").replace("]", ")")
            lines.append(f"**{label}** \u2014 \u201c{display}\u201d [{number}]")
            citations.append(dict(n=number, evidence_id=passage.evidence_id, quote=quote))
            if number >= max(3, len(named)):
                break
        status = "partial" if len(per_paper) < len(named) else "answered"
        text = "Matching passages from the local library\n\n" + "\n\n".join(lines)
        if not lines:
            status, text = "not_found", "No matching passages. Try a paper name and a specific term."
        result, problems = check(json.dumps(dict(status=status, answer=text, citations=citations)), evidence)
        step.output = {
            "verified": sum(c.verified for c in result.citations),
            "citations": len(lines),
            "problems": problems,
        }
        return result


def _rank(chunks: list[Chunk], terms: set[str], named: bool) -> list[tuple[Chunk, str]]:
    candidates = []
    for rank, chunk in enumerate(chunks):
        best = -1.0
        quote = ""
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", chunk.text):
            words = sentence.split()
            if len(words) < 4 or len(sentence) < 16:
                continue
            for start in range(0, len(words), 32):
                fragment = " ".join(words[start : start + 40])
                matched = terms.intersection(tokens(fragment))
                if (terms and not matched) or len(fragment) < 16 or len(fragment) > 900:
                    continue
                score = len(matched) + 0.4 * fragment.endswith(".") + 0.3 * (start == 0)
                # Prefer a specific model identifier over a generic mention of the task.
                if any("-" in token and set(token.split("-")) & terms for token in tokens(fragment)):
                    score += 2.0
                if "model" in terms and re.search(r"\b[\w-]+-\d{2,}\b", fragment):
                    score += 1.5
                score += 0.5 * bool(re.search(r"\d+%", fragment))
                score -= 0.7 * bool(re.search(r"\bet al\.|https?://", fragment))
                if score > best:
                    best, quote = score, fragment
        if quote:
            priority = best + (0.5 if named and chunk.page == 1 else 0) + 1 / (rank + 1)
            candidates.append((priority, chunk, quote))
    return [(chunk, quote) for _, chunk, quote in sorted(candidates, key=lambda item: -item[0])]
