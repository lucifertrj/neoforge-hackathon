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


def search(query: str, k: int = TOP_K, paper_id: str | None = None) -> list[dict]:
    from qdrant_client.models import FieldCondition, Filter, MatchValue

    qv = next(iter(embedder().query_embed(query))).tolist()
    flt = Filter(must=[FieldCondition(key="paper_id", match=MatchValue(value=paper_id))]) if paper_id else None
    hits = client().query_points(COLLECTION, query=qv, limit=k, query_filter=flt).points
    return [{**h.payload, "score": round(h.score, 3)} for h in hits]


if __name__ == "__main__":
    build()
