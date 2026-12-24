"""One search engine, four modes: bm25, dense, hybrid, rerank."""
import numpy as np
from fastembed.common.model_description import ModelSource
from fastembed.rerank.cross_encoder import TextCrossEncoder

from .bm25 import BM25Search
from .data import ARTIFACTS, load_products
from .dense import MODEL_CACHE, DenseSearch, gpu_options
from .features import narrowest_widths
from .synonyms import expand

MODES = ("bm25", "dense", "hybrid", "rerank")
RERANKER = "Xenova/ms-marco-MiniLM-L-6-v2"
TUNED_RERANKER = ARTIFACTS / "finetune" / "onnx_reranker"
TUNED_SEES_TYPE = False  # whether the tuned reranker was trained with the product type in front of the text
FUSION_DEPTH = 100  # results taken from each retriever before fusing
# (k, dense weight) per embedding model, chosen on the tuning queries. Weight 0 = BM25 only, 1 = dense only.
FUSION = {"base": (10, 0.6), "tuned": (60, 0.6)}
RERANK_DEPTH = 50


def rrf(rankings, weights, k=10):
    """Weighted reciprocal rank fusion of lists of ids, best first."""
    scores: dict[int, float] = {}
    for ranking, w in zip(rankings, weights):
        for rank, doc in enumerate(ranking, 1):
            scores[doc] = scores.get(doc, 0.0) + w / (k + rank)
    return sorted(scores.items(), key=lambda x: (-x[1], x[0]))


class SearchEngine:
    def __init__(self, dense=None, version=None):
        """version: "base", "tuned", or None for the tuned models if they have been built."""
        self.products = load_products()
        self.texts = self.products.text.tolist()
        self.ratings = self.products.average_rating.to_numpy()
        self.classes = self.products.classes.tolist()
        self.bm25 = BM25Search(self.texts)
        self.dense = dense or DenseSearch(version)
        self.tuned_reranker = self.dense.version == "tuned" and (TUNED_RERANKER / "model.onnx").exists()
        self._reranker = None

    @property
    def reranker(self):
        if self._reranker is None:
            name, where = RERANKER, {}
            if self.tuned_reranker:
                name, where = "furniture-reranker", {"specific_model_path": str(TUNED_RERANKER)}
                if name not in {m["model"] for m in TextCrossEncoder.list_supported_models()}:
                    TextCrossEncoder.add_custom_model(name, sources=ModelSource(hf=name), model_file="model.onnx")
            self._reranker = TextCrossEncoder(name, cache_dir=MODEL_CACHE, **where, **gpu_options())
        return self._reranker

    def _mask(self, product_class=None, min_rating=None, max_width=None):
        if not product_class and not min_rating and not max_width:
            return None
        mask = np.ones(len(self.products), bool)
        if product_class:
            mask &= np.fromiter((product_class in c for c in self.classes), bool, len(mask))
        if min_rating:
            mask &= self.ratings >= min_rating  # unrated products (NaN) are excluded
        if max_width:
            mask &= narrowest_widths() <= max_width  # so are products with no listed width
        return mask

    def rerank(self, query, rows):
        if not rows:
            return []
        texts = [self.texts[i] for i in rows]
        if self.tuned_reranker and TUNED_SEES_TYPE:
            texts = [f"{', '.join(self.classes[i])}. {t}" if self.classes[i] else t for i, t in zip(rows, texts)]
        scores = list(self.reranker.rerank(query, texts, batch_size=16))
        return sorted(zip(rows, map(float, scores)), key=lambda x: -x[1])

    def search(self, query, mode="hybrid", k=10, product_class=None, min_rating=None, max_width=None, synonyms=True):
        """[(row, score)], best first. Filters apply before ranking, inside each retriever.

        Synonyms only affect hybrid and rerank, so bm25 and dense stay clean baselines.
        """
        if mode not in MODES:
            raise ValueError(f"mode must be one of {MODES}")
        query = query.strip()
        if not query:
            return []
        if synonyms and mode in ("hybrid", "rerank"):
            query, _ = expand(query)
        depth = k if mode in ("bm25", "dense") else max(k, FUSION_DEPTH)
        filters = {"product_class": product_class, "min_rating": min_rating, "max_width": max_width}
        mask, keyword, dense = self._mask(**filters), [], []
        if mode != "dense":
            keyword = self.bm25.search(query, depth, mask)
        if mode != "bm25":
            dense = self.dense.search(query, depth, mask, **filters)
        if mode == "bm25":
            return keyword
        if mode == "dense":
            return dense
        k_rrf, weight = FUSION[self.dense.version]
        fused = rrf([[i for i, _ in keyword], [i for i, _ in dense]], [1 - weight, weight], k_rrf)
        if mode == "hybrid":
            return fused[:k]
        head = self.rerank(query, [i for i, _ in fused[:RERANK_DEPTH]])
        return (head + fused[RERANK_DEPTH:])[:k]

    def similar(self, row, k=6):
        """Products whose text means nearly the same, leaving out the product itself."""
        return [(i, s) for i, s in self.dense.nearest(self.dense.vectors[row], k + 1) if i != row][:k]
