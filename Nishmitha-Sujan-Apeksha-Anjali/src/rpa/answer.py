"""The answer contract, and the check that every quote really is in the source."""

import json
import re
import unicodedata
from typing import Any

from . import tables
from .models import Answer, Chunk, Citation, Passage, Source

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "status": {
            "type": "string",
            "enum": ["answered", "partial", "not_found"],
            "description": "answered: every part of the question is covered by the passages. partial: some parts "
            "are; the text says which are missing. not_found: the passages do not answer it.",
        },
        "answer": {
            "type": "string",
            "description": "The answer in Markdown. Put a marker such as [1] after each statement it supports. "
            "Start each paragraph, list item and table row on a new line, with a blank line before a list or table.",
        },
        "citations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "n": {"type": "integer", "description": "The number used in the marker."},
                    "evidence_id": {"type": "string", "description": "The passage's id, such as E3."},
                    "quote": {
                        "type": "string",
                        "description": "Words copied exactly from that passage, 5 to 40 of them, that support "
                        "the statement. For a table, copy the whole row.",
                    },
                },
                "required": ["n", "evidence_id", "quote"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["status", "answer", "citations"],
    "additionalProperties": False,
}

MIN_QUOTE = 12  # characters after normalising; anything shorter matches by accident
_MARKER = re.compile(r"\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\]")


class Evidence:
    """Every passage shown to the model in one run, under the short ID it cites."""

    def __init__(self) -> None:
        self.passages: dict[str, Passage] = {}
        self._by_chunk: dict[str, Passage] = {}

    def add(self, chunk: Chunk, source: Source) -> Passage:
        if chunk.chunk_id not in self._by_chunk:
            passage = Passage(evidence_id=f"E{len(self.passages) + 1}", chunk=chunk, source=source)
            self.passages[passage.evidence_id] = self._by_chunk[chunk.chunk_id] = passage
        return self._by_chunk[chunk.chunk_id]


def render(passages: list[Passage]) -> str:
    """Passages as the model sees them. Text from a paper cannot close its own tag and pose as instructions."""
    out = []
    for p in passages:
        c = p.chunk
        page = f' page="{c.page}"' if c.page else ""
        warning = ' warning="some rows damaged"' if c.kind == "table" and tables.split(c.text)[1] else ""
        text = re.sub(r"<(/?)passage", r"<\1 passage", c.text, flags=re.I)
        out.append(
            f'<passage id="{p.evidence_id}" paper="{c.paper_id}" title="{_attr(c.title)}" '
            f'section="{_attr(c.section)}"{page}{warning}>\n{text}\n</passage>'
        )
    return "\n".join(out)


def _attr(text: str) -> str:
    return text.replace('"', "'").replace("<", "‹").replace(">", "›")


def check(raw: str, evidence: Evidence) -> tuple[Answer, list[str]]:
    """Parses the model's answer and verifies it. Returns the answer and what is wrong with it.

    The status can only be lowered here: nothing is "answered" without a quote found in its source, and one
    bad citation makes the whole answer "partial".
    """
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("status") not in ("answered", "partial", "not_found"):
            raise ValueError("invalid answer status")
        if not isinstance(data.get("answer"), str) or not isinstance(data.get("citations"), list):
            raise ValueError("expected answer text and a citation list")
        text, status = data["answer"].strip(), data["status"]
        cited = [Citation(n=c["n"], evidence_id=c["evidence_id"], quote=c["quote"]) for c in data["citations"]]
    except (ValueError, KeyError, TypeError) as e:
        return Answer(status="unsupported", text=raw), [f"the reply did not follow the answer format ({e})"]

    markers = {int(n) for group in _MARKER.findall(text) for n in re.split(r"\s*,\s*", group)}
    if len({c.n for c in cited}) != len(cited):
        return Answer(status="unsupported", text=text), ["citation numbers must be unique"]
    cited = [c for c in cited if c.n in markers]
    problems = [f"[{n}] appears in the text but has no citation" for n in sorted(markers - {c.n for c in cited})]
    for c in cited:
        passage = evidence.passages.get(c.evidence_id)
        if passage is None:
            problems.append(f"[{c.n}] cites {c.evidence_id}, which is not a passage you were shown")
            continue
        # A real quote filed under a neighbouring passage of the same paper is corrected here. Under a
        # different paper it stays wrong: the sentence may credit the wrong authors.
        if not quote_in(c.quote, passage.chunk.text):
            for other in evidence.passages.values():
                if other.chunk.paper_id == passage.chunk.paper_id and quote_in(c.quote, other.chunk.text):
                    passage, c.evidence_id = other, other.evidence_id
                    break
        chunk = passage.chunk
        c.paper_id, c.title, c.section, c.page = chunk.paper_id, chunk.title, chunk.section, chunk.page
        c.url = f"https://arxiv.org/abs/{chunk.paper_id}"
        c.verified = quote_in(c.quote, chunk.text)
        if not c.verified:
            problems.append(f"[{c.n}] the quote is not in {c.evidence_id} word for word: {c.quote[:120]!r}")
        elif chunk.kind == "table":
            readable, damaged = tables.split(chunk.text)
            if damaged and not quote_in(c.quote, readable):
                c.warning = "This table was damaged when the PDF was read. Compare the numbers with the PDF."
                problems.append(
                    f"[{c.n}] quotes a damaged table row: several rows ran together or its label is missing, so its "
                    "numbers may belong to something else. Support the statement from another passage, or say that "
                    "this table could not be read reliably and name its page"
                )

    if status != "not_found":
        if not any(c.verified for c in cited):
            status = "unsupported"
            problems = problems or ["the answer has no citations"]
        elif problems:
            status = "partial"
    return Answer(status=status, text=text, citations=sorted(cited, key=lambda c: c.n)), problems


def quote_in(quote: str, source: str) -> bool:
    """True when the quote is in the source, ignoring layout: spacing, line-break hyphens, table bars, case.

    Numbers are never bent: digits, decimal points, signs, ranges, and comparison symbols must match, and a
    match may not begin or end inside a number. "..." may join pieces that appear in that order.
    """
    pieces = [_normalise(p) for p in re.split(r"\[?(?:\.{3}|…)\]?", quote)]
    pieces = [p for p in pieces if p]
    if not pieces or min(map(len, pieces)) < MIN_QUOTE:
        return False
    pattern = ".*?".join(
        (r"(?<![\d-])(?<!\d\.)" if p[0].isdigit() else "")
        + re.escape(p)
        + (r"(?![\d%])(?![.-]\d)" if p[-1].isdigit() else "")
        for p in pieces
    )
    return re.search(pattern, _normalise(source), re.S) is not None


def _normalise(text: str) -> str:
    # Control characters must never collide with the numeric punctuation markers below.
    text = re.sub(r"[\x00-\x02]", "", unicodedata.normalize("NFKC", text).lower())
    text = re.sub("[\u2010-\u2015\u2212]", "-", text)
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)  # 1,000 = 1000
    keep = {".": r"(?<=\d)\.(?=\d)", "-": r"(?<=\d)-(?=\d)|(?<!\w)-(?=\d)", " ": r"(?<=[\d%])[^\w%<>=+\0\1]+(?=\d)"}
    marks = dict(zip(keep, "\0\1\2", strict=True))  # characters that carry meaning beside a digit
    for char, where in keep.items():
        text = re.sub(where, marks[char], text)
    text = re.sub(r"[^\w%<>=+≤≥\0\1\2]|_", "", text)
    for char, mark in marks.items():
        text = text.replace(mark, char)
    return text
