"""HTTP API and web page. Start with: uvicorn furniture_search.api:app"""
import re
import threading
import time
from collections import Counter
from contextlib import asynccontextmanager
from typing import Literal

import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from .data import ROOT, load_qrels, load_queries
from .engine import SearchEngine
from .features import details, narrowest_widths
from .synonyms import expand

LABELS = {1.0: "exact", 0.5: "partial", 0.0: "irrelevant"}
state = {}
lock = threading.Lock()  # embedded Qdrant and the models are not safe for parallel use


@asynccontextmanager
async def lifespan(_):
    engine = SearchEngine()
    engine.search("sofa", "rerank", 5)  # load every model before the first visitor
    narrowest_widths()
    state["engine"] = engine
    state["rows"] = {int(p): i for i, p in enumerate(engine.products.product_id)}
    state["query_ids"] = {q.strip().lower(): int(i) for i, q in
                          zip(load_queries().query_id, load_queries()["query"])}
    state["qrels"] = load_qrels()
    yield
    engine.dense.close()


app = FastAPI(title="Furniture search", lifespan=lifespan)


def tidy(text: str, sentences: bool = False) -> str:
    """Undo the dataset's tokenised spacing. Display only, never used for search."""
    text = re.sub(r"\s*''", "″", text)
    text = re.sub(r"\s+([.,;:!?)’%])", r"\1", text)
    text = re.sub(r"([(’])\s+", r"\1", text)
    text = re.sub(r"([a-z]{2}[.!?])(?!com\b|net\b|org\b)([a-z]{2})", r"\1 \2", text)  # "pleasing.constructed"
    text = re.sub(r"\s+", " ", text).strip()
    starts = r"(^|[.!?] )([a-z])" if sentences else r"(^)([a-z])"
    return re.sub(starts, lambda m: m[1] + m[2].upper(), text)


def describe(row: int, judged: dict | None = None) -> dict:
    engine = state["engine"]
    p = engine.products.iloc[row]
    pid, rated = int(p.product_id), not np.isnan(p.average_rating)
    return {
        "id": pid, "name": tidy(p.product_name), "classes": engine.classes[row],
        "description": tidy(p.product_description, sentences=True),
        "rating": float(p.average_rating) if rated else None,
        "rating_count": int(p.rating_count) if rated else 0,
        "label": LABELS.get((judged or {}).get(pid)), **details(row),
    }


@app.get("/api/search")
def search(
    q: str = Query(max_length=300),
    mode: Literal["bm25", "dense", "hybrid", "rerank"] = "hybrid",
    k: int = Query(10, ge=1, le=50),
    product_class: str | None = None,
    min_rating: float | None = Query(None, ge=0, le=5),
    max_width: float | None = Query(None, gt=0, le=300),
    compare: bool = False,
):
    """compare=true also returns the keyword-only ranking, so the page needs one request."""
    engine = state["engine"]
    judged = state["qrels"].get(state["query_ids"].get(q.strip().lower()), {})

    def run(how):
        start = time.perf_counter()
        hits = engine.search(q, how, k, product_class or None, min_rating, max_width)
        return hits, round((time.perf_counter() - start) * 1000, 1)

    with lock:
        hits, took = run(mode)
        keyword, keyword_took = run("bm25") if compare else ([], None)
    return {
        "query": q, "mode": mode, "took_ms": took, "labelled_query": bool(judged),
        "added": expand(q)[1] if mode in ("hybrid", "rerank") else [],
        "results": [{**describe(i, judged), "score": s} for i, s in hits],
        "keyword": {"took_ms": keyword_took, "results": [{**describe(i, judged), "score": s} for i, s in keyword]}
        if compare else None,
    }


@app.get("/api/products/{product_id}")
def product(product_id: int):
    row = state["rows"].get(product_id)
    if row is None:
        raise HTTPException(404, "No product has this number.")
    with lock:
        similar = state["engine"].similar(row)
    return {**describe(row), "similar": [describe(i) for i, _ in similar]}


@app.get("/api/classes")
def classes():
    counts = Counter(c for cs in state["engine"].classes for c in cs)
    return [{"name": c, "count": n} for c, n in sorted(counts.items()) if n >= 20]


app.mount("/", StaticFiles(directory=ROOT / "web" / "dist", html=True))
