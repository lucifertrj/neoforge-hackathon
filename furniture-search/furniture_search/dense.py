"""Meaning-based search: FastEmbed vectors, compared exactly in memory or in Qdrant."""
import os
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding
from fastembed.common.model_description import ModelSource, PoolingType
from qdrant_client import QdrantClient, models

from .data import ARTIFACTS

BASE_MODEL = "BAAI/bge-small-en-v1.5"
TUNED_DIR = ARTIFACTS / "finetune" / "onnx"
# Each model keeps its own vectors and collection, so one can never be read with the other.
VERSIONS = {
    "base": {"vectors": ARTIFACTS / "product_vectors.npy", "chunks": ARTIFACTS / "embeddings", "collection": "products"},
    "tuned": {"vectors": ARTIFACTS / "product_vectors_tuned.npy", "chunks": ARTIFACTS / "embeddings_tuned",
              "collection": "products_tuned"},
}
MODEL_CACHE = os.environ.get("FASTEMBED_CACHE_PATH", str(Path.home() / ".cache" / "fastembed"))
# BGE models are trained with this instruction on short queries. FastEmbed does not add it.
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def default_version() -> str:
    """The fine-tuned model once it exists. EMBEDDER=base or EMBEDDER=tuned overrides that."""
    return os.environ.get("EMBEDDER") or ("tuned" if VERSIONS["tuned"]["vectors"].exists() else "base")


def gpu_options() -> dict:
    """USE_GPU=1 runs models on the GPU through DirectML (needs onnxruntime-directml)."""
    if os.environ.get("USE_GPU") == "1":
        return {"providers": [("DmlExecutionProvider", {"device_id": 0})]}
    return {}


def get_model(version: str = "base") -> TextEmbedding:
    if version == "base":
        return TextEmbedding(BASE_MODEL, cache_dir=MODEL_CACHE, **gpu_options())
    name = "furniture/bge-small-tuned"
    if name not in {m["model"] for m in TextEmbedding.list_supported_models()}:
        TextEmbedding.add_custom_model(name, pooling=PoolingType.CLS, normalization=True,
                                       sources=ModelSource(hf=name), dim=384, model_file="model.onnx")
    return TextEmbedding(name, specific_model_path=str(TUNED_DIR), **gpu_options())


def get_client() -> QdrantClient | None:
    """A Qdrant server if QDRANT_URL is set, embedded Qdrant if USE_QDRANT=1, else None."""
    if url := os.environ.get("QDRANT_URL"):
        return QdrantClient(url=url, api_key=os.environ.get("QDRANT_API_KEY"))
    if os.environ.get("USE_QDRANT") == "1":
        return QdrantClient(path=str(ARTIFACTS / "qdrant"))
    return None


def make_filter(product_class=None, min_rating=None, max_width=None):
    must = []
    if product_class:
        must.append(models.FieldCondition(key="classes", match=models.MatchValue(value=product_class)))
    if min_rating:
        must.append(models.FieldCondition(key="rating", range=models.Range(gte=min_rating)))
    if max_width:
        must.append(models.FieldCondition(key="width", range=models.Range(lte=max_width)))
    return models.Filter(must=must) if must else None


class DenseSearch:
    """Compares the query with every product. That is exact, and for 42,994 products a
    matrix product takes a few milliseconds, against most of a second in embedded Qdrant."""

    def __init__(self, version=None, client=None, prefix=QUERY_PREFIX):
        self.version = version or default_version()
        self.files = VERSIONS[self.version]
        self.model, self.prefix = get_model(self.version), prefix
        self.client = client or get_client()
        self.vectors = np.load(self.files["vectors"])

    def embed_query(self, query: str) -> np.ndarray:
        return next(iter(self.model.embed([self.prefix + query])))

    def search(self, query: str, k: int, mask: np.ndarray | None = None, **filters) -> list[tuple[int, float]]:
        vector = self.embed_query(query)
        if self.client:
            hits = self.client.query_points(
                self.files["collection"], query=vector.tolist(), limit=k,
                query_filter=make_filter(**filters), with_payload=False).points
            return [(int(h.id), float(h.score)) for h in hits]
        return self.nearest(vector, k, mask)

    def nearest(self, vector, k, mask=None):
        scores = self.vectors @ np.asarray(vector, np.float32)
        if mask is not None:
            scores = np.where(mask, scores, -np.inf)
        k = min(k, len(scores))
        top = np.argpartition(-scores, k - 1)[:k]
        top = top[np.lexsort((top, -scores[top]))]
        return [(int(i), float(scores[i])) for i in top if np.isfinite(scores[i])]

    def close(self):
        if self.client:
            self.client.close()
