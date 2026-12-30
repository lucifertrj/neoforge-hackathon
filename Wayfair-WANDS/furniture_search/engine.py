import numpy as np
from fastembed import TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder
from qdrant_client import QdrantClient, models

from . import config
from .bm25 import BM25
from .data import load_products

COLLECTION = "products"


def rrf(rankings, k=60, limit=50):
    """Reciprocal rank fusion: each list adds 1 / (k + rank) to a product."""
    scores = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores, key=scores.get, reverse=True)[:limit]


class Engine:
    def __init__(self):
        self.products = load_products()
        self.bm25 = BM25(self.products["text"])
        self.model = TextEmbedding(config.DENSE_MODEL, specific_model_path=config.DENSE_PATH)
        self.reranker = None
        self.client = (QdrantClient(url=config.QDRANT_URL, timeout=120) if config.QDRANT_URL
                       else QdrantClient(path=str(config.QDRANT_PATH)))
        self._index()

    def _vectors(self):
        if config.CACHE.exists():
            return np.load(config.CACHE)
        print("Embedding products (first run only, takes several minutes)...")
        # The model reads at most 512 tokens, so very long text is cut first
        texts = [t[:1200] for t in self.products["text"]]
        # Similar lengths in one batch means less padding and faster embedding
        order = np.argsort([len(t) for t in texts])
        out = np.zeros((len(texts), 384), dtype=np.float32)
        for n, vec in enumerate(self.model.embed([texts[i] for i in order], batch_size=32)):
            out[order[n]] = vec
            if n % 4000 == 0:
                print(f"  {n}/{len(texts)}", flush=True)
        config.CACHE.parent.mkdir(parents=True, exist_ok=True)
        np.save(config.CACHE, out)
        return out

    def _index(self):
        if self.client.collection_exists(COLLECTION):
            if self.client.count(COLLECTION).count == len(self.products):
                return
            self.client.delete_collection(COLLECTION)
        vectors = self._vectors()
        self.client.create_collection(COLLECTION, vectors_config=models.VectorParams(
            size=vectors.shape[1], distance=models.Distance.COSINE))
        for start in range(0, len(vectors), 1000):
            rows = self.products.iloc[start:start + 1000]
            self.client.upsert(COLLECTION, points=[models.PointStruct(
                id=start + i, vector=vectors[start + i].tolist(),
                payload={"product_class": r.product_class, "rating": float(r.average_rating)})
                for i, r in enumerate(rows.itertuples())])

    def dense(self, query, k=50, product_class=None, min_rating=0.0):
        must = []
        if product_class:
            must.append(models.FieldCondition(key="product_class",
                        match=models.MatchValue(value=product_class)))
        if min_rating:
            must.append(models.FieldCondition(key="rating", range=models.Range(gte=min_rating)))
        vector = next(iter(self.model.query_embed(query))).tolist()
        hits = self.client.query_points(COLLECTION, query=vector, limit=k,
                                        query_filter=models.Filter(must=must) if must else None)
        return [p.id for p in hits.points]

    def keyword(self, query, k=50, product_class=None, min_rating=0.0):
        mask = None
        if product_class or min_rating:
            mask = (self.products["average_rating"] >= min_rating).to_numpy()
            if product_class:
                mask = mask & (self.products["product_class"] == product_class).to_numpy()
        return self.bm25.search(query, k, mask)

    def hybrid(self, query, k=50, **filters):
        return rrf([self.keyword(query, k, **filters), self.dense(query, k, **filters)], limit=k)

    def rerank(self, query, k=50, **filters):
        if self.reranker is None:
            self.reranker = TextCrossEncoder(config.RERANK_MODEL,
                                             specific_model_path=config.RERANK_PATH)
        candidates = self.hybrid(query, 50, **filters)
        if not candidates:
            return []
        docs = [self.products["text"].iat[i][:1200] for i in candidates]
        scores = list(self.reranker.rerank(query, docs))
        order = np.argsort(-np.array(scores), kind="stable")
        return [candidates[i] for i in order][:k]
