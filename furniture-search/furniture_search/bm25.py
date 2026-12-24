"""Keyword search: BM25 with English stemming."""
import bm25s
import numpy as np
import Stemmer

_stemmer = Stemmer.Stemmer("english")


def tokenize(texts):
    return bm25s.tokenize(texts, stopwords="en", stemmer=_stemmer, show_progress=False, return_ids=False)


class BM25Search:
    def __init__(self, texts, k1=1.2, b=0.75, tokens=None):
        self.index = bm25s.BM25(k1=k1, b=b)
        self.index.index(tokens if tokens is not None else tokenize(texts), show_progress=False)

    def search(self, query: str, k: int, mask: np.ndarray | None = None) -> list[tuple[int, float]]:
        """[(row, score)]. Rows sharing no word with the query are never returned,
        because padding the list with them would hand them credit during fusion."""
        terms = tokenize([query])[0]
        if not terms:
            return []
        scores = self.index.get_scores(terms)
        if mask is not None:
            scores = np.where(mask, scores, 0.0)
        k = min(k, len(scores))
        top = np.argpartition(-scores, k - 1)[:k]
        top = top[np.lexsort((top, -scores[top]))]
        return [(int(i), float(scores[i])) for i in top if scores[i] > 0]
