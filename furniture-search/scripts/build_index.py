"""Load product vectors plus filter fields into Qdrant: python scripts/build_index.py [base|tuned].

Optional. Search compares vectors in memory unless QDRANT_URL or USE_QDRANT=1 is set."""
import os
import sys
from pathlib import Path

import numpy as np
from qdrant_client import models

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from furniture_search.data import load_products
from furniture_search.dense import VERSIONS, get_client
from furniture_search.features import narrowest_widths

version = sys.argv[1] if len(sys.argv) > 1 else "base"
COLLECTION = VERSIONS[version]["collection"]
products, vectors = load_products(), np.load(VERSIONS[version]["vectors"])
os.environ.setdefault("USE_QDRANT", "1")
client = get_client()
if client.collection_exists(COLLECTION):
    client.delete_collection(COLLECTION)
client.create_collection(COLLECTION, vectors_config=models.VectorParams(
    size=vectors.shape[1], distance=models.Distance.COSINE))
if local := getattr(client._client, "collections", None):
    # Embedded mode commits every product separately, about 7 minutes in total. Relaxing
    # SQLite's crash safety is fine here: the index can always be rebuilt from the vectors.
    db = local[COLLECTION].storage.storage
    db.execute("PRAGMA synchronous=OFF")
    db.execute("PRAGMA journal_mode=MEMORY")
payload = [
    {"classes": c, "rating": None if np.isnan(r) else float(r), "width": None if np.isnan(w) else float(w)}
    for c, r, w in zip(products.classes, products.average_rating, narrowest_widths())
]
client.upload_collection(COLLECTION, vectors=vectors, payload=payload, ids=range(len(vectors)), batch_size=1000)
if not local:  # filter indexes only exist on a server
    client.create_payload_index(COLLECTION, "classes", models.PayloadSchemaType.KEYWORD)
    client.create_payload_index(COLLECTION, "rating", models.PayloadSchemaType.FLOAT)
    client.create_payload_index(COLLECTION, "width", models.PayloadSchemaType.FLOAT)
print("indexed", client.count(COLLECTION).count)
client.close()
