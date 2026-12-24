import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.getenv("WANDS_DIR", ROOT / "data" / "WANDS" / "dataset"))
CACHE = ROOT / "data" / "embeddings.npy"
QDRANT_PATH = ROOT / "qdrant_data"
QDRANT_URL = os.getenv("QDRANT_URL")
DENSE_MODEL = "BAAI/bge-small-en-v1.5"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
# Optional folders holding already-downloaded model files (for offline machines)
DENSE_PATH = os.getenv("DENSE_MODEL_PATH")
RERANK_PATH = os.getenv("RERANK_MODEL_PATH")
