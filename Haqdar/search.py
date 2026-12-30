"""Hybrid search: vector search (ChromaDB) combined with BM25 keyword search."""
import json, re, time
import numpy as np
from ingest import SCHEMES, make_chunks

MODEL = "BAAI/bge-small-en-v1.5"
_model, _client, _index = None, None, {}

def embed(texts, query=False):
    global _model
    if _model is None:
        from fastembed import TextEmbedding
        _model = TextEmbedding(MODEL)
    return [v.tolist() for v in (_model.query_embed(texts) if query else _model.embed(texts, batch_size=32))]

def words(t): return re.findall(r"[a-z0-9]+", t.lower())

def scale(x):
    lo, hi = x.min(), x.max()
    return (x - lo) / (hi - lo) if hi > lo else np.zeros_like(x)

class Index:
    def __init__(self, size):
        global _client
        import chromadb
        from rank_bm25 import BM25Okapi
        if _client is None: _client = chromadb.PersistentClient(path="data/chroma")
        self.chunks = make_chunks(json.loads(SCHEMES.read_text(encoding="utf-8")), size)
        n = len(self.chunks)
        self.col = _client.get_or_create_collection(f"schemes_{size}", metadata={"hnsw:space": "cosine"}, embedding_function=None)
        if self.col.count() != n:
            print(f"  embedding {n} chunks of up to {size} words...", flush=True)
            _client.delete_collection(f"schemes_{size}")
            self.col = _client.create_collection(f"schemes_{size}", metadata={"hnsw:space": "cosine"}, embedding_function=None)
            vecs = embed([c["text"] for c in self.chunks])
            for i in range(0, n, 500):
                self.col.add(ids=[str(j) for j in range(i, min(n, i + 500))], embeddings=vecs[i:i + 500])
        got = self.col.get(include=["embeddings"])
        order = np.argsort([int(i) for i in got["ids"]])
        self.vecs = np.array(got["embeddings"])[order]
        self.vecs /= np.linalg.norm(self.vecs, axis=1, keepdims=True)
        self.bm25 = BM25Okapi([words(c["text"]) for c in self.chunks])

    def search(self, question, k, w):
        """Returns the k best chunks by S = w*V' + (1-w)*B'."""
        q = np.array(embed([question], query=True)[0]); q /= np.linalg.norm(q)
        s = w * scale(self.vecs @ q) + (1 - w) * scale(np.array(self.bm25.get_scores(words(question))))
        return [self.chunks[i] for i in np.argsort(-s)[:k]]

def get_index(size):
    if size not in _index: _index[size] = Index(size)
    return _index[size]

def score(questions, size, k, w):
    """Recall@k, average search time (s) and average context tokens (about 4 characters each)."""
    ix = get_index(size); hit, sec, tok = 0, 0.0, 0.0
    for q in questions:
        t = time.perf_counter(); got = ix.search(q["question"], k, w); sec += time.perf_counter() - t
        hit += any(c["scheme"] == q["expected"] for c in got); tok += sum(len(c["text"]) for c in got) / 4
    n = len(questions)
    return {"hits": hit, "n": n, "recall": hit / n, "time": sec / n, "tokens": tok / n}
