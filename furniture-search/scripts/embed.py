"""Embed all products: python scripts/embed.py [base|tuned]. Safe to stop and rerun: finished
chunks are kept. Delete the version's chunk folder first if its model has changed."""
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from furniture_search.data import load_products
from furniture_search.dense import VERSIONS, get_model

version = sys.argv[1] if len(sys.argv) > 1 else "base"
texts = load_products().text.to_numpy()
order = np.argsort([len(t) for t in texts], kind="stable")  # similar lengths together = little padding
model, out = get_model(version), VERSIONS[version]["chunks"]
out.mkdir(parents=True, exist_ok=True)
CHUNK = 2000
for n, start in enumerate(range(0, len(order), CHUNK)):
    f = out / f"chunk_{n:03d}.npz"
    if f.exists():
        continue
    rows, t = order[start:start + CHUNK], time.time()
    vecs = np.asarray(list(model.passage_embed(texts[rows].tolist(), batch_size=32)), dtype=np.float32)
    tmp = f.with_suffix(".tmp.npz")
    np.savez(tmp, rows=rows, vecs=vecs)
    tmp.replace(f)
    print(f"{start + len(rows)}/{len(order)} {len(rows) / (time.time() - t):.0f} docs/s", flush=True)

full = None
for f in sorted(out.glob("chunk_???.npz")):
    d = np.load(f)
    full = np.zeros((len(texts), d["vecs"].shape[1]), np.float32) if full is None else full
    full[d["rows"]] = d["vecs"]
assert (np.linalg.norm(full, axis=1) > 0.99).all(), "some products have no embedding"
np.save(VERSIONS[version]["vectors"], full)
print("saved", full.shape, version)
