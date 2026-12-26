"""The frozen evaluation questions."""

import hashlib
from collections import Counter
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel

from ..answer import quote_in
from ..library import Library
from ..models import PaperMeta

Type = Literal["single_fact", "comparison", "new_paper"]
TYPES: dict[Type, str] = {
    "single_fact": "Single fact",
    "comparison": "Comparison",
    "new_paper": "New paper needed",
}


class Evidence(BaseModel):
    paper: str
    quote: str


class Question(BaseModel):
    id: str
    type: Type
    question: str
    gold: str
    evidence: list[Evidence]

    @property
    def papers(self) -> set[str]:
        return {e.paper for e in self.evidence}


def load(path: Path) -> list[Question]:
    return [Question(**q) for q in yaml.safe_load(path.read_text(encoding="utf-8"))["questions"]]


def fingerprint(path: Path) -> str:
    """Stored with every run, so scores from two versions of the questions are never mixed."""
    return _digest(path.read_bytes().replace(b"\r\n", b"\n"))


def matches_fingerprint(path: Path, saved: object) -> bool:
    """Accept older runs made on Windows, where Git checked out CRLF."""
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return saved in (_digest(data), _digest(data.replace(b"\n", b"\r\n")))


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:12]


def structure_problems(questions: list[Question], corpus: set[str]) -> list[str]:
    """What can be checked without the papers."""
    bad = [f"{t}: {n} questions, want 10" for t in TYPES if (n := Counter(q.type for q in questions)[t]) != 10]
    bad += [f"{i} is used {n} times" for i, n in Counter(q.id for q in questions).items() if n > 1]
    for q in questions:
        if q.type == "new_paper" and q.papers & corpus:
            bad.append(f"{q.id}: its paper is in the corpus, so nothing new is needed")
        if q.type != "new_paper" and not q.papers <= corpus:
            bad.append(f"{q.id}: its paper is not in the corpus")
        if q.type == "comparison" and len(q.papers) < 2:
            bad.append(f"{q.id}: a comparison needs two papers")
    return bad


def evidence_problems(questions: list[Question], library: Library) -> list[str]:
    """Gold quotes that are not word for word in the parsed paper."""
    return [
        f"{q.id}: not found in {e.paper}: {e.quote}"
        for q in questions
        for e in q.evidence
        if not any(quote_in(e.quote, c.text) for c in library.get(PaperMeta(paper_id=e.paper, title=e.paper)).chunks)
    ]
