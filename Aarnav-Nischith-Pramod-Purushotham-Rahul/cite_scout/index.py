"""Vector search (Qdrant, embedded) plus BM25, combined with Reciprocal Rank Fusion."""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import Literal, Protocol, Sequence

import numpy as np

from .config import Settings
from .models import Chunk

Mode = Literal["dense", "bm25", "hybrid"]
STOP = set("a an and are as at be by do does for from how in is it of on or that the this to was what "
           "which with who why when where their they them its into than between paper papers".split())


def tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in STOP]


class Embedder(Protocol):
    name: str
    def documents(self, texts: list[str]) -> np.ndarray: ...
    def query(self, text: str) -> np.ndarray: ...


class FastEmbedder:
    def __init__(self, model: str) -> None:
        from fastembed import TextEmbedding
        self.name = model
        self._model = TextEmbedding(model)

    def documents(self, texts: list[str]) -> np.ndarray:
        return np.array(list(self._model.passage_embed(texts)), dtype=np.float32)

    def query(self, text: str) -> np.ndarray:
        return np.array(next(iter(self._model.query_embed(text))), dtype=np.float32)


class HashEmbedder:
    """Hashed bag of words. It lets tests run offline and is not meant for real use."""
    name = "hash-512"

    def _one(self, text: str) -> np.ndarray:
        v = np.zeros(512, dtype=np.float32)
        for t in tokenize(text):
            v[int(hashlib.md5(t.encode()).hexdigest(), 16) % 512] += 1
        return v / (np.linalg.norm(v) or 1)

    def documents(self, texts: list[str]) -> np.ndarray:
        return np.stack([self._one(t) for t in texts])

    query = _one


def make_embedder(s: Settings) -> Embedder:
    if s.embed_backend == "hash":
        return HashEmbedder()
    if s.embed_backend == "fastembed":
        return FastEmbedder(s.embed_model)
    raise ValueError(f"EMBED_BACKEND must be 'fastembed' or 'hash', not {s.embed_backend!r}")


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.2, b: float = 0.75) -> None:
        tokens = [tokenize(d) for d in docs]
        lengths = [len(t) for t in tokens]
        avg = (sum(lengths) / len(lengths) if lengths else 0) or 1
        self.postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
        for i, doc in enumerate(tokens):
            for term, tf in Counter(doc).items():
                self.postings[term].append((i, tf * (k1 + 1) / (tf + k1 * (1 - b + b * lengths[i] / avg))))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.postings.items()}

    def search(self, query: str, k: int, allowed: set[int] | None = None) -> list[int]:
        scores: dict[int, float] = defaultdict(float)
        for term in set(tokenize(query)):
            for i, weight in self.postings.get(term, ()):
                if allowed is None or i in allowed:
                    scores[i] += self.idf[term] * weight
        return sorted(scores, key=lambda i: (-scores[i], i))[:k]


class Index:
    """One set of chunks. Opened from disk for the library, or in memory for one question."""

    def __init__(self, chunks: list[Chunk], embedder: Embedder, client,
                 k1: float = 1.2, b: float = 0.75) -> None:
        self.chunks, self.embedder, self.client = chunks, embedder, client
        self.k1, self.b = k1, b
        self.bm25 = BM25([c.search_text for c in chunks], k1, b)

    @staticmethod
    def _fill(client, chunks: list[Chunk], embedder: Embedder) -> None:
        from qdrant_client import models as qm
        vectors = embedder.documents([c.search_text for c in chunks])
        client.create_collection("chunks", vectors_config=qm.VectorParams(
            size=vectors.shape[1], distance=qm.Distance.COSINE))
        client.upload_points("chunks", [
            qm.PointStruct(id=i, vector=v.tolist(), payload={"paper_id": c.paper_id})
            for i, (c, v) in enumerate(zip(chunks, vectors))])

    @classmethod
    def in_memory(cls, chunks: list[Chunk], embedder: Embedder, k1: float = 1.2, b: float = 0.75) -> "Index":
        from qdrant_client import QdrantClient
        client = QdrantClient(":memory:")
        cls._fill(client, chunks, embedder)
        return cls(chunks, embedder, client, k1, b)

    @classmethod
    def from_settings(cls, s: Settings, embedder: Embedder) -> "Index":
        return cls.open(embedder, s.index_dir, s.bm25_k1, s.bm25_b)

    @classmethod
    def build(cls, chunks: list[Chunk], embedder: Embedder, path: Path) -> "Index":
        from qdrant_client import QdrantClient
        shutil.rmtree(path, ignore_errors=True)
        path.mkdir(parents=True)
        client = QdrantClient(path=str(path / "qdrant"))
        cls._fill(client, chunks, embedder)
        with open(path / "chunks.jsonl", "w", encoding="utf-8") as f:
            f.writelines(json.dumps(asdict(c)) + "\n" for c in chunks)
        (path / "meta.json").write_text(json.dumps({"embedder": embedder.name, "chunks": len(chunks)}))
        return cls(chunks, embedder, client)

    @classmethod
    def open(cls, embedder: Embedder, path: Path, k1: float = 1.2, b: float = 0.75) -> "Index":
        from qdrant_client import QdrantClient
        if not (path / "meta.json").exists():
            raise FileNotFoundError("No index yet. Run: python -m cite_scout ingest")
        built_with = json.loads((path / "meta.json").read_text())["embedder"]
        if built_with != embedder.name:
            raise RuntimeError(f"The index was built with {built_with}, but the setting is "
                               f"{embedder.name}. Run: python -m cite_scout ingest")
        with open(path / "chunks.jsonl", encoding="utf-8") as f:
            chunks = [Chunk(**json.loads(line)) for line in f]
        return cls(chunks, embedder, QdrantClient(path=str(path / "qdrant")), k1, b)

    def dense(self, vector: np.ndarray, k: int, paper_ids: list[str] | None) -> list[int]:
        from qdrant_client import models as qm
        where = qm.Filter(must=[qm.FieldCondition(key="paper_id", match=qm.MatchAny(any=paper_ids))]) \
            if paper_ids else None
        hits = self.client.query_points("chunks", query=vector.tolist(), limit=k, query_filter=where).points
        return [int(h.id) for h in hits]

    def keyword(self, query: str, k: int, paper_ids: list[str] | None) -> list[int]:
        allowed = {i for i, c in enumerate(self.chunks) if c.paper_id in paper_ids} if paper_ids else None
        return self.bm25.search(query, k, allowed)


def rrf(rankings: Sequence[list[str]], k: int = 60, weights: Sequence[float] | None = None) -> list[str]:
    """Reciprocal Rank Fusion: each list adds weight / (k + rank) to an item's score."""
    scores: dict[str, float] = defaultdict(float)
    for ranking, weight in zip(rankings, weights or [1.0] * len(rankings)):
        for rank, item in enumerate(ranking, 1):
            scores[item] += weight / (k + rank)
    return sorted(scores, key=lambda i: (-scores[i], i))


class Retriever:
    """Searches the library plus any papers fetched for the current question only.

    Fetched papers stay in a separate in-memory index. Otherwise one system's download
    would enlarge the library for the next system and make the comparison unfair.
    """

    def __init__(self, base: Index, rrf_k: int = 60, dense_weight: float = 1, pool: int = 30) -> None:
        self.base, self.rrf_k, self.dense_weight, self.pool = base, rrf_k, dense_weight, pool
        self.extra: list[Index] = []

    @classmethod
    def from_settings(cls, s: Settings, embedder: Embedder) -> "Retriever":
        return cls(Index.from_settings(s, embedder), s.rrf_k, s.dense_weight, s.pool)

    def add_temporary(self, chunks: list[Chunk]) -> None:
        self.extra.append(Index.in_memory(chunks, self.base.embedder, self.base.k1, self.base.b))

    def reset(self) -> None:
        self.extra.clear()

    def search(self, query: str, k: int, mode: Mode = "hybrid",
               paper_ids: list[str] | None = None) -> list[Chunk]:
        found: dict[str, Chunk] = {}
        rankings: list[list[str]] = []
        weights: list[float] = []
        pool = k if mode != "hybrid" else max(self.pool, k)
        vector = self.base.embedder.query(query) if mode != "bm25" else None
        for index in [self.base, *self.extra]:
            lists = []
            if vector is not None:
                lists.append(index.dense(vector, pool, paper_ids))
                weights.append(self.dense_weight if mode == "hybrid" else 1)
            if mode != "dense":
                lists.append(index.keyword(query, pool, paper_ids))
                weights.append(1)
            for ranking in lists:
                ids = [index.chunks[i].chunk_id for i in ranking]
                found |= {index.chunks[i].chunk_id: index.chunks[i] for i in ranking}
                rankings.append(ids)
        return [found[i] for i in rrf(rankings, self.rrf_k, weights)[:k]]
