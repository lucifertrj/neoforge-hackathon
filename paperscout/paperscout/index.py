"""Embed the chunks with FastEmbed and store them in a local Qdrant index (no Docker needed).

    python -m paperscout.index            # uses PARSER from config/.env (default pymupdf)
    PARSER=docling python -m paperscout.index
"""
from __future__ import annotations

import json
import time
from functools import lru_cache

from .config import CHUNKS_FILE, COLLECTION, EMBED_MODEL, INDEX_DIR, TOP_K


@lru_cache(maxsize=1)
def embedder():
    from fastembed import TextEmbedding

    return TextEmbedding(EMBED_MODEL)


@lru_cache(maxsize=1)
def client():
    import atexit

    from qdrant_client import QdrantClient

    qc = QdrantClient(path=str(INDEX_DIR))
    atexit.register(qc.close)  # close cleanly, or local Qdrant prints an error at exit
    return qc


def load_chunks() -> list[dict]:
    with CHUNKS_FILE.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def build() -> None:
    from qdrant_client.models import Distance, PointStruct, VectorParams

    chunks = load_chunks()
    t0 = time.time()
    # Embed title + section + text, so a chunk keeps some context about where it came from.
    docs = [f"{c['title']}\n{c['section']}\n{c['text']}" for c in chunks]
    vectors = list(embedder().embed(docs, batch_size=64))
    qc = client()
    if qc.collection_exists(COLLECTION):
        qc.delete_collection(COLLECTION)
    qc.create_collection(COLLECTION, vectors_config=VectorParams(size=len(vectors[0]), distance=Distance.COSINE))
    qc.upsert(COLLECTION, points=[PointStruct(id=i, vector=v.tolist(), payload=c) for i, (v, c) in enumerate(zip(vectors, chunks))])
    print(f"indexed {len(chunks)} {CHUNKS_FILE.name} chunks with {EMBED_MODEL} in {time.time() - t0:.0f}s -> {INDEX_DIR}")


def search(query: str, k: int = TOP_K, paper_id: str | None = None, collection: str = COLLECTION) -> list[dict]:
    """Dense search only. The baseline and Solutions A and B use this."""
    from qdrant_client.models import FieldCondition, Filter, MatchValue

    qc = client()
    if not qc.collection_exists(collection):
        return []
    qv = next(iter(embedder().query_embed(query))).tolist()
    flt = Filter(must=[FieldCondition(key="paper_id", match=MatchValue(value=paper_id))]) if paper_id else None
    hits = qc.query_points(collection, query=qv, limit=k, query_filter=flt).points
    return [{**h.payload, "score": round(h.score, 3)} for h in hits]


# ---------- Solution C: hybrid search and papers added while answering ----------

LIVE = "live_papers"  # papers the agent downloads with add_paper; kept apart so the base index never changes
_TOKEN = __import__("re").compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


@lru_cache(maxsize=1)
def _bm25():
    from rank_bm25 import BM25Okapi

    chunks = load_chunks()
    return BM25Okapi([_tokens(f"{c['title']} {c['section']} {c['text']}") for c in chunks]), chunks


def hybrid_search(query: str, k: int = TOP_K, paper_id: str | None = None) -> list[dict]:
    """BM25 + dense, merged with reciprocal rank fusion, plus any papers added while answering.

    Dense search alone misses exact names such as H-MEM or MINJA; BM25 catches them.
    """
    pool = 30
    dense = search(query, pool, paper_id)
    bm25, chunks = _bm25()
    scores = bm25.get_scores(_tokens(query))
    order = [i for i in sorted(range(len(chunks)), key=lambda i: -scores[i])
             if scores[i] > 0 and (paper_id is None or chunks[i]["paper_id"] == paper_id)][:pool]
    fused: dict[str, dict] = {}
    for rank_list in (dense, [chunks[i] for i in order]):
        for rank, c in enumerate(rank_list):
            entry = fused.setdefault(c["chunk_id"], {**c, "rrf": 0.0})
            entry["rrf"] += 1 / (60 + rank)
    live = search(query, k, paper_id, collection=LIVE)
    for rank, c in enumerate(live):  # live papers were asked for explicitly, so rank them alongside the best
        fused.setdefault(c["chunk_id"], {**c, "rrf": 0.0})["rrf"] += 2 / (60 + rank)
    best = sorted(fused.values(), key=lambda c: -c["rrf"])[:k]
    return [{**c, "score": round(c.pop("rrf"), 4)} for c in best]


def add_live_chunks(chunks: list[dict]) -> int:
    """Embed and store chunks of a paper the agent just downloaded."""
    from qdrant_client.models import Distance, PointStruct, VectorParams

    qc = client()
    vectors = list(embedder().embed([f"{c['title']}\n{c['section']}\n{c['text']}" for c in chunks], batch_size=64))
    if not qc.collection_exists(LIVE):
        qc.create_collection(LIVE, vectors_config=VectorParams(size=len(vectors[0]), distance=Distance.COSINE))
    start = qc.count(LIVE).count
    qc.upsert(LIVE, points=[PointStruct(id=start + i, vector=v.tolist(), payload=c)
                            for i, (v, c) in enumerate(zip(vectors, chunks))])
    return len(chunks)


def reset_live() -> None:
    """Forget papers added while answering (used before an evaluation run, so every run starts the same)."""
    if client().collection_exists(LIVE):
        client().delete_collection(LIVE)


if __name__ == "__main__":
    build()
