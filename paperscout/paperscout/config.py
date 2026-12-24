"""Paths and settings, all in one place. Override any of them with environment variables."""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional
    pass

ROOT = Path(__file__).resolve().parent.parent
# The collection in use. data/ is the default collection; other topics live in data/collections/<name>/
# (see library.py). PAPERSCOUT_DATA points at another collection's folder.
DATA_DIR = Path(os.getenv("PAPERSCOUT_DATA") or ROOT / "data")
PDF_DIR = DATA_DIR / "pdfs"
PARSED_DIR = DATA_DIR / "parsed"
# Which parser's output to use: "docling" (the case study's choice) or "pymupdf" (fast fallback).
PARSER = os.getenv("PARSER", "pymupdf")
CHUNKS_FILE = DATA_DIR / f"chunks.{PARSER}.jsonl"
INDEX_DIR = DATA_DIR / f"qdrant-{PARSER}"
TRACE_DIR = ROOT / "evals" / "traces"

COLLECTION = "papers"
EMBED_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")
TOP_K = int(os.getenv("TOP_K", "5"))

# LLM: any OpenAI-compatible endpoint. Default is a local Ollama model, so no key is needed.
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "ollama")
LLM_MODEL = os.getenv("LLM_MODEL", "qwen2.5:7b")
