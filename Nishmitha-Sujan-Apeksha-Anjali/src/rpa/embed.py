"""Text → vectors: a small dense model for meaning, BM25 weights for exact terms and names."""

import math
import re
import zlib
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol


class Embedder(Protocol):
    name: str
    dim: int

    def documents(self, texts: Sequence[str]) -> list[list[float]]: ...
    def query(self, text: str) -> list[float]: ...


class FastEmbedder:
    def __init__(self, name: str, cache_dir: Path):
        from fastembed import TextEmbedding

        self.name = name
        # The copy on disk first: otherwise every start contacts the model hub, and its outage becomes ours.
        try:
            self._model: Any = TextEmbedding(name, threads=3, cache_dir=str(cache_dir), local_files_only=True)
        except Exception:
            self._model = TextEmbedding(name, threads=3, cache_dir=str(cache_dir))
        self.dim = len(self.query("dimension"))

    def documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [v.tolist() for v in self._model.passage_embed(list(texts), batch_size=16)]

    def query(self, text: str) -> list[float]:
        return next(iter(self._model.query_embed(text))).tolist()


# BM25 term weights. Qdrant multiplies them by inverse document frequency at query time (Modifier.IDF),
# so the index stays correct as papers are added.
_K1, _B, _AVG_TOKENS = 1.2, 0.75, 170.0
_TOKEN = re.compile(r"[a-z0-9]+(?:[-.][a-z0-9]+)*")
_STOP = frozenset(
    "a an and are as at be been but by can did do does for from had has have how in into is it its of on or "
    "our such than that the their them then there these they this those to was we were what when where which "
    "while who will with would you".split()
)


def tokens(text: str) -> list[str]:
    out = []
    for word in _TOKEN.findall(text.lower()):
        parts = re.split(r"[-.]", word)
        # "gpt-4" is indexed as itself and as its parts, so both spellings match
        out += [_stem(p) for p in ([word, *parts] if len(parts) > 1 else [word]) if p not in _STOP]
    return out


def _stem(word: str) -> str:
    """Plurals only: enough to match "memories" with "memory" without conflating technical terms."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def bm25_document(text: str) -> tuple[list[int], list[float]]:
    terms = tokens(text)
    norm = _K1 * (1 - _B + _B * len(terms) / _AVG_TOKENS)
    return _sparse({t: n * (_K1 + 1) / (n + norm) for t, n in Counter(terms).items()})


def bm25_query(text: str) -> tuple[list[int], list[float]]:
    return _sparse(dict.fromkeys(tokens(text), 1.0))


def _sparse(weights: dict[str, float]) -> tuple[list[int], list[float]]:
    merged: dict[int, float] = {}
    for term, w in weights.items():
        i = zlib.crc32(term.encode())
        merged[i] = max(merged.get(i, 0.0), w)
    return list(merged), list(merged.values())


class HashEmbedder:
    """Deterministic, download-free vectors for tests. Not for real use."""

    name, dim = "test-hash", 64

    def documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.query(t) for t in texts]

    def query(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for t in tokens(text):
            v[zlib.crc32(t.encode()) % self.dim] += 1.0
        n = math.sqrt(sum(x * x for x in v))
        return [x / n for x in v] if n else [1.0] + [0.0] * (self.dim - 1)
