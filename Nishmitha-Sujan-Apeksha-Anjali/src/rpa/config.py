"""Settings. Every value can be overridden with an RPA_* environment variable or a .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

Effort = Literal["low", "medium", "high", "xhigh", "max"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RPA_", env_file=".env", extra="ignore")

    # Where things live
    data_dir: Path = Path("data")
    runs_dir: Path = Path("runs")
    corpus_file: Path = Path("corpus/papers.yaml")

    # Qdrant: leave the URL empty to use the embedded, single-process store under data_dir.
    qdrant_url: str = ""
    qdrant_api_key: str = ""

    # Models
    model: str = "gemini-helium"  # a Gemini or Claude model; the name decides which API is used
    answer_effort: Effort = "medium"
    helper_effort: Effort = "low"  # grading and routing
    max_output_tokens: int = 16_000
    llm_timeout_s: float = 120
    embed_model: str = "BAAI/bge-small-en-v1.5"
    docling_artifacts: Path | None = None  # None lets Docling download its models on first use

    # Retrieval
    retrieval_mode: Literal["dense", "bm25", "hybrid"] = "hybrid"
    top_k: int = Field(12, ge=1, le=30)
    arxiv_results: int = Field(5, ge=1, le=20)
    max_section_chars: int = 24_000

    # Limits for one question
    max_tool_calls: int = Field(5, ge=1, le=5)
    deadline_s: float = 240
    max_cost_usd: float = 0.75

    # arXiv terms of use: at most one request every three seconds, one connection.
    arxiv_min_interval_s: float = Field(3.0, ge=3.0)
    arxiv_cache_hours: float = 24
    max_pdf_mb: int = 40
    max_pdf_pages: int = 60

    # API server
    api_keys: str = ""  # comma-separated; required to listen beyond localhost
    max_concurrent_questions: int = Field(4, ge=1)
    daily_budget_usd: float = Field(0, ge=0)  # the server takes no new questions once this is spent; 0 is no limit
    trace_days: int = Field(0, ge=0)  # the server deletes older traces; 0 keeps them

    @property
    def api_key_set(self) -> frozenset[str]:
        return frozenset(k.strip() for k in self.api_keys.split(",") if k.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
