
import os
from pathlib import Path
from functools import lru_cache

from dotenv import load_dotenv
from qdrant_client import QdrantClient
from cognee import config as cognee_config

ROOT_DIR = Path(__file__).resolve().parent

load_dotenv(ROOT_DIR / ".env")

DATA_DIR = ROOT_DIR / "data"
SYSTEM_DIR = ROOT_DIR / "cognee_system"
COGNEE_VECTOR_DIR = ROOT_DIR / "cognee_vectors"
QDRANT_DIR = ROOT_DIR / "qdrant_data"

for folder in [DATA_DIR, SYSTEM_DIR, COGNEE_VECTOR_DIR, QDRANT_DIR]:
    folder.mkdir(parents=True, exist_ok=True)

cognee_config.system_root_directory(str(SYSTEM_DIR))
cognee_config.data_root_directory(str(DATA_DIR))

cognee_config.set_relational_db_config({
    "db_provider": "sqlite"
})

cognee_config.set_vector_db_config({
    "vector_db_provider": "lancedb",
    "vector_db_url": str(COGNEE_VECTOR_DIR),
    "vector_db_subprocess_enabled": True
})

@lru_cache(maxsize=1)
def get_qdrant_client():
    return QdrantClient(path=str(QDRANT_DIR))

