"""Small data types shared by every module."""
from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Paper:
    paper_id: str
    title: str
    year: int = 0
    abstract: str = ""
    version: str = ""
    aliases: list[str] = field(default_factory=list)
    alt_titles: list[str] = field(default_factory=list)


@dataclass
class Section:
    title: str
    text: str


@dataclass
class ParsedPaper:
    paper_id: str
    title: str
    year: int
    parser: str
    sections: list[Section]
    references: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ParsedPaper":
        return cls(**{**d, "sections": [Section(**s) for s in d["sections"]]})


@dataclass
class Chunk:
    chunk_id: str
    paper_id: str
    title: str
    year: int
    section: str
    text: str

    @property
    def search_text(self) -> str:
        """Title and section go in front, so a bare paragraph keeps its context."""
        return f"{self.title}. {self.section}. {self.text}"


@dataclass
class Evidence:
    """Something the model may cite, by its number `n`."""
    n: int
    paper_id: str
    title: str
    section: str
    text: str


@dataclass
class Answer:
    text: str
    evidence: list[Evidence]
    refused: bool = False
    route: str = ""
    invalid_citations: list[int] = field(default_factory=list)

    @property
    def cited_numbers(self) -> list[int]:
        return sorted(set(citation_numbers(self.text)))

    @property
    def cited(self) -> list[Evidence]:
        used = set(self.cited_numbers)
        return [e for e in self.evidence if e.n in used]


CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def citation_numbers(text: str) -> list[int]:
    return [int(n) for group in CITATION.findall(text) for n in group.split(",")]


class Trace:
    """Step-by-step log with running token, time and network totals."""

    def __init__(self) -> None:
        self.steps: list[dict[str, Any]] = []
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.network_seconds = 0.0
        self._start = time.perf_counter()

    def add(self, step: str, **data: Any) -> None:
        self.steps.append({"t": round(time.perf_counter() - self._start, 3), "step": step, **data})

    @property
    def seconds(self) -> float:
        return time.perf_counter() - self._start
