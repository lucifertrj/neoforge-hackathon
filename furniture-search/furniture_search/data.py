"""Load WANDS and turn its labels into graded relevance."""
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATASET = ROOT / "data" / "WANDS" / "dataset"
ARTIFACTS = ROOT / "artifacts"
RESULTS = ROOT / "results"

GAIN = {"Exact": 1.0, "Partial": 0.5, "Irrelevant": 0.0}


def _read(name: str) -> pd.DataFrame:
    return pd.read_csv(DATASET / f"{name}.csv", sep="\t")


@lru_cache(maxsize=1)
def load_products() -> pd.DataFrame:
    """Products in file order. Row number is used as the internal document index."""
    p = _read("product").rename(columns={"category hierarchy": "category"})
    p["product_name"] = p.product_name.astype(str)
    p["product_description"] = p.product_description.fillna("")
    # Every retriever sees exactly this text, so comparisons are like for like.
    p["text"] = (p.product_name + ". " + p.product_description).str.strip()
    # A product can belong to several classes: "Sofas|Sectionals".
    p["classes"] = p.product_class.fillna("").map(lambda s: [c for c in s.split("|") if c])
    return p


@lru_cache(maxsize=1)
def load_queries() -> pd.DataFrame:
    return _read("query")


@lru_cache(maxsize=1)
def load_qrels() -> dict[int, dict[int, float]]:
    """{query_id: {product_id: gain}}.

    1,575 (query, product) pairs are labelled more than once and 14 of those
    disagree. We keep the more generous label in those 14 cases.
    """
    labels = _read("label")
    labels["gain"] = labels.label.map(GAIN)
    best = labels.groupby(["query_id", "product_id"]).gain.max()
    qrels: dict[int, dict[int, float]] = {int(q): {} for q in load_queries().query_id}
    for (qid, pid), gain in best.items():
        qrels[int(qid)][int(pid)] = float(gain)
    return qrels


def split_queries(dev_size: int = 160, seed: int = 13) -> tuple[list[int], list[int]]:
    """Fixed dev/test split. Tune on dev, report on test."""
    ids = np.sort(load_queries().query_id.to_numpy())
    shuffled = np.random.default_rng(seed).permutation(ids)
    return sorted(map(int, shuffled[:dev_size])), sorted(map(int, shuffled[dev_size:]))
