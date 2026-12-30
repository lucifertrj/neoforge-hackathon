"""Checks written in code, so the model cannot talk its way past them."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .models import CITATION, Evidence, citation_numbers

REFUSAL = "NOT_FOUND"
SENTENCE = re.compile(r"(?<=[.!?\]])\s+(?=[A-Z*\"'(-])")
NUMBER = re.compile(r"\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
WORDS = {w: str(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen twenty".split())}


@dataclass
class Check:
    text: str
    dropped: list[dict] = field(default_factory=list)


def is_refusal(text: str) -> bool:
    return REFUSAL in text or not text.strip()


def numbers_in(text: str) -> set[str]:
    found = {n.replace(",", "") for n in NUMBER.findall(text)}
    return found | {WORDS[w] for w in re.findall(r"[a-z]+", text.lower()) if w in WORDS}


def check_answer(text: str, evidence: list[Evidence], question: str = "") -> Check:
    """Keep only sentences that cite real evidence and whose digits appear in it.

    An uncited sentence borrows the next citation in its paragraph, because models
    often cite once at the end. A paragraph with no citation at all is removed.
    """
    by_number = {e.n: e for e in evidence}
    in_question = numbers_in(question)
    kept_paragraphs, dropped = [], []
    for paragraph in text.split("\n"):
        if not paragraph.strip():
            continue
        sentences = SENTENCE.split(paragraph.strip())
        cites = [[n for n in citation_numbers(s) if n in by_number] for s in sentences]
        kept = []
        for i, sentence in enumerate(sentences):
            sources = cites[i] or next((c for c in cites[i + 1:] if c), None) \
                or next((c for c in reversed(cites[:i]) if c), [])
            clean = CITATION.sub(lambda m: _keep_valid(m, by_number), sentence)
            if not sources:
                dropped.append({"sentence": sentence, "why": "no valid citation"})
                continue
            claim = re.sub(r"^\s*\d+[.)]\s+", "", CITATION.sub("", sentence))  # drop list numbering
            digits = {n.replace(",", "") for n in NUMBER.findall(claim)}
            allowed = in_question.union(*(
                numbers_in(f"{by_number[n].title} {by_number[n].section} {by_number[n].text}")
                for n in sources))
            unsupported = sorted(digits - allowed)
            if unsupported:
                dropped.append({"sentence": sentence, "why": f"numbers not in source: {unsupported}"})
                continue
            kept.append(clean.strip())
        # Borrowed citations vanish if their sentence was dropped, so check again.
        if kept and citation_numbers(" ".join(kept)):
            kept_paragraphs.append(" ".join(kept))
        elif kept:
            dropped.append({"sentence": " ".join(kept), "why": "its cited sentence was removed"})
    return Check("\n".join(kept_paragraphs), dropped)


def _keep_valid(match: re.Match, valid: dict[int, Evidence]) -> str:
    numbers = [n for n in citation_numbers(match.group(0)) if n in valid]
    return f"[{', '.join(map(str, numbers))}]" if numbers else ""
