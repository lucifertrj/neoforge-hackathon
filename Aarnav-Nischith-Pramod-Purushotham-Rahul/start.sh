#!/bin/sh
# Sets up CiteScout on the first run, then opens the demo page.
set -e
cd "$(dirname "$0")"
command -v ollama >/dev/null || { echo "Install Ollama first: https://ollama.com"; exit 1; }
[ -x .venv/bin/python ] || python3 -m venv .venv
[ -f .env ] || cp .env.example .env
.venv/bin/python -m pip install -q -r requirements.txt
ollama pull qwen2.5:7b
[ -f data/index/meta.json ] || .venv/bin/python -m cite_scout ingest
.venv/bin/python -m streamlit run app.py
