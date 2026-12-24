import re
from collections import Counter

import numpy as np
import snowballstemmer

STEMMER = snowballstemmer.stemmer("english")


def tokenize(text):
    return STEMMER.stemWords(re.findall(r"[a-z0-9]+", text.lower()))


class BM25:
    def __init__(self, texts, k1=1.2, b=0.75):
        docs = [Counter(tokenize(t)) for t in texts]
        lengths = np.array([sum(d.values()) for d in docs], dtype=np.float32)
        norm = k1 * (1 - b + b * lengths / lengths.mean())
        postings = {}
        for i, doc in enumerate(docs):
            for term, tf in doc.items():
                postings.setdefault(term, []).append((i, tf))
        self.n = len(docs)
        self.index = {}
        for term, rows in postings.items():
            ids = np.array([r[0] for r in rows])
            tf = np.array([r[1] for r in rows], dtype=np.float32)
            idf = np.log(1 + (self.n - len(ids) + 0.5) / (len(ids) + 0.5))
            self.index[term] = (ids, idf * tf * (k1 + 1) / (tf + norm[ids]))

    def search(self, query, k=50, mask=None):
        scores = np.zeros(self.n, dtype=np.float32)
        for term in tokenize(query):
            if term in self.index:
                ids, weights = self.index[term]
                scores[ids] += weights
        if mask is not None:
            scores[~mask] = 0
        top = np.argsort(-scores, kind="stable")[:k]
        return [int(i) for i in top if scores[i] > 0]
