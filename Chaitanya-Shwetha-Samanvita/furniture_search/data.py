import pandas as pd

from .config import DATA

GAIN = {"Exact": 1.0, "Partial": 0.5, "Irrelevant": 0.0}


def read(name):
    return pd.read_csv(DATA / name, sep="\t")


def load_products():
    p = read("product.csv")
    p["product_name"] = p["product_name"].fillna("")
    p["product_class"] = p["product_class"].fillna("Unknown")
    p["product_description"] = p["product_description"].fillna("")
    p["average_rating"] = p["average_rating"].fillna(0.0)
    p["text"] = p["product_name"] + ". " + p["product_description"]
    return p.reset_index(drop=True)


def load_queries():
    return read("query.csv")


def load_labels():
    """Return {query_id: {product_id: gain}}."""
    labels = {}
    for r in read("label.csv").itertuples():
        judged = labels.setdefault(r.query_id, {})
        judged[r.product_id] = max(GAIN[r.label], judged.get(r.product_id, 0.0))
    return labels
