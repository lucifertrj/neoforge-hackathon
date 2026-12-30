"""Embeddings (FastEmbed, runs locally) and a local on-disk Qdrant index."""
from functools import lru_cache
import atexit
from fastembed import TextEmbedding
from qdrant_client import QdrantClient, models

from . import config


@lru_cache(maxsize=1)
def embedder():
    return TextEmbedding(config.EMBED_MODEL)


@lru_cache(maxsize=1)
def client():
    db = QdrantClient(path=config.INDEX_PATH)
    atexit.register(db.close)
    return db

def embed_text(chunk):
    header = f"{chunk['title']} | {chunk['heading_path']}"
    context = chunk.get("context", "")
    return f"{header}\n{context}\n{chunk['text']}"


def build(chunks):
    vectors = [v.tolist() for v in embedder().embed([embed_text(c) for c in chunks])]
    db = client()
    if db.collection_exists(config.COLLECTION):
        db.delete_collection(config.COLLECTION)
    db.create_collection(
        config.COLLECTION,
        vectors_config=models.VectorParams(size=len(vectors[0]), distance=models.Distance.COSINE),
    )
    db.upload_points(
        config.COLLECTION,
        [models.PointStruct(id=i, vector=v, payload=c) for i, (v, c) in enumerate(zip(vectors, chunks))],
    )


def search(question, top_k=config.TOP_K):
    vector = next(iter(embedder().query_embed(question))).tolist()
    hits = client().query_points(config.COLLECTION, query=vector, limit=top_k).points
    return [hit.payload for hit in hits]
