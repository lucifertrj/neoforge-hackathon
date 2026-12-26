"""All settings live here. Values come from the environment or a .env file."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _env(name: str, default: str) -> str:
    return os.getenv(name) or default


def _tuned(name: str, default: float) -> float:
    """A search setting chosen by `python -m evals.tune`, or its default before tuning."""
    path = Path(_env("DATA_DIR", str(ROOT / "data"))) / "tuned.json"
    return json.loads(path.read_text()).get(name, default) if path.exists() else default


@dataclass(frozen=True)
class Settings:
    # Model
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "ollama"))
    llm_model: str = field(default_factory=lambda: _env("LLM_MODEL", "qwen2.5:7b"))
    llm_base_url: str = field(default_factory=lambda: _env("LLM_BASE_URL", "http://localhost:11434"))
    llm_api_key: str = field(default_factory=lambda: _env("LLM_API_KEY", ""), repr=False)
    llm_num_ctx: int = field(default_factory=lambda: int(_env("LLM_NUM_CTX", "8192")))
    llm_timeout: float = field(default_factory=lambda: float(_env("LLM_TIMEOUT", "300")))
    # Retrieval
    embed_backend: str = field(default_factory=lambda: _env("EMBED_BACKEND", "fastembed"))
    embed_model: str = field(default_factory=lambda: _env("EMBED_MODEL", "BAAI/bge-small-en-v1.5"))
    chunk_words: int = 220
    chunk_overlap: int = 40
    top_k: int = 5
    # Hybrid search. The defaults are common published values; evals/tune.py picks better ones.
    rrf_k: int = field(default_factory=lambda: int(_tuned("rrf_k", 60)))
    dense_weight: float = field(default_factory=lambda: float(_tuned("dense_weight", 1)))
    pool: int = field(default_factory=lambda: int(_tuned("pool", 30)))
    bm25_k1: float = field(default_factory=lambda: float(_tuned("bm25_k1", 1.2)))
    bm25_b: float = field(default_factory=lambda: float(_tuned("bm25_b", 0.75)))
    # Agent
    max_tool_calls: int = 5  # the cap set by the case study
    # Ingestion
    pdf_parser: str = field(default_factory=lambda: _env("PDF_PARSER", "auto"))
    arxiv_delay: float = field(default_factory=lambda: float(_env("ARXIV_DELAY", "3")))
    data_dir: Path = field(default_factory=lambda: Path(_env("DATA_DIR", str(ROOT / "data"))))
    manifest: Path = ROOT / "data" / "corpus.json"

    @property
    def bundled_metadata(self) -> Path:
        """Titles, abstracts and versions of the library papers, shipped with the project."""
        return self.manifest.parent / "arxiv_metadata.json"

    @property
    def pdf_dir(self) -> Path:
        return self.data_dir / "pdfs"

    @property
    def parsed_dir(self) -> Path:
        return self.data_dir / "parsed"

    @property
    def index_dir(self) -> Path:
        return self.data_dir / "index"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def metadata_path(self) -> Path:
        return self.data_dir / "metadata.json"

    @property
    def graph_path(self) -> Path:
        return self.data_dir / "graph.json"
