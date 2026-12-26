"""Compares retrieval methods on the tuning queries (not on the evaluation questions)."""

import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import yaml
from pydantic import BaseModel

from ..answer import quote_in
from ..config import Settings
from ..index import PaperIndex
from ..models import Chunk

RERANKER = "Xenova/ms-marco-MiniLM-L-6-v2"


class DevQuery(BaseModel):
    kind: str  # "keywords" or "plain"
    query: str
    paper: str
    text: str

    def rank(self, found: list[Chunk]) -> int:
        """Position of the first right passage, from 1, or 0."""
        return next((n for n, c in enumerate(found, 1) if c.paper_id == self.paper and quote_in(self.text, c.text)), 0)


class Score(BaseModel):
    name: str
    found: dict[str, int]  # by kind of query
    total: int
    mrr: float
    ms: float
    missed: list[str]


def load(path: Path) -> list[DevQuery]:
    targets = yaml.safe_load(path.read_text(encoding="utf-8"))["targets"]
    return [
        DevQuery(kind=kind, query=t[kind], paper=t["paper"], text=t["text"])
        for kind in ("keywords", "plain")
        for t in targets
    ]


def compare(index: PaperIndex, queries: list[DevQuery], settings: Settings) -> list[Score]:
    k = settings.top_k
    methods: dict[str, Callable[[str], list[Chunk]]] = {
        "dense": lambda q: index.search(q, k, "dense"),
        "bm25": lambda q: index.search(q, k, "bm25"),
        "hybrid": lambda q: index.search(q, k, "hybrid"),
        "hybrid + reranker": _reranked(index, k, settings.data_dir / "models"),
    }
    scores = []
    for name, search in methods.items():
        search("warm up")
        start = time.perf_counter()
        ranks = [q.rank(search(q.query)) for q in queries]
        ms = 1000 * (time.perf_counter() - start) / len(queries)
        scores.append(
            Score(
                name=name,
                found=dict(Counter(q.kind for q, r in zip(queries, ranks, strict=True) if r)),
                total=len(queries),
                mrr=sum(1 / r for r in ranks if r) / len(queries),
                ms=ms,
                missed=[q.query for q, r in zip(queries, ranks, strict=True) if not r],
            )
        )
    return scores


def _reranked(index: PaperIndex, k: int, cache: Path, pool: int = 30) -> Callable[[str], list[Chunk]]:
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    model = TextCrossEncoder(RERANKER, cache_dir=str(cache))

    def search(query: str) -> list[Chunk]:
        found = index.search(query, pool, "hybrid")
        marks = list(model.rerank(query, [f"{c.section}\n{c.text}" for c in found]))
        return [c for _, c in sorted(zip(marks, found, strict=True), key=lambda p: -p[0])][:k]

    return search
