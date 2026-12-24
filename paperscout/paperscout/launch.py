"""Get everything ready, then open the web demo. Run by start.cmd / start.sh; safe to run again (skips done steps).

    python -m paperscout.launch
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time

from .config import DATA_DIR, INDEX_DIR, PDF_DIR, ROOT

PY = sys.executable


def step(title: str) -> None:
    print(f"\n==> {title}", flush=True)


def run(*args: str) -> None:
    subprocess.run([PY, "-m", *args], cwd=ROOT, check=True)


def env_settings() -> dict:
    env = ROOT / ".env"
    if not env.exists():
        shutil.copy(ROOT / ".env.example", env)
    out = {}
    for line in env.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def ollama_ready(model: str) -> bool:
    """If the .env points at local Ollama and Ollama is installed, make sure the model is there."""
    exe = shutil.which("ollama")
    if not exe:
        print("   Ollama is not installed. Either install it (https://ollama.com/download) and run this again,\n"
              "   or paste an API key on the website's Settings tab (OpenRouter, OpenAI, Groq, ...).")
        return False
    have = subprocess.run([exe, "list"], capture_output=True, text=True).stdout
    if model.split(":")[0] not in have:
        print(f"   downloading {model} (about 4.7 GB, once)...")
        subprocess.run([exe, "pull", model], check=False)
    return True


def main() -> None:
    t0 = time.time()
    print("PaperScout setup. Steps already done are skipped.")

    step("1/5 LLM settings")
    s = env_settings()
    base = s.get("LLM_BASE_URL", "http://localhost:11434/v1")
    if "localhost" in base or "127.0.0.1" in base:
        ollama_ready(s.get("LLM_MODEL", "qwen2.5:7b"))
    else:
        print(f"   using {base} with model {s.get('LLM_MODEL')}")

    step("2/5 papers (the 24 arXiv PDFs we evaluated on, 3 seconds apart as the arXiv API asks)")
    listed = json.loads((DATA_DIR / "papers.json").read_text(encoding="utf-8"))
    missing = [p for p in listed if not (PDF_DIR / f"{p['paper_id']}.pdf").exists()]
    if missing:
        print(f"   downloading {len(missing)} papers, about {len(missing) * 5 // 60 + 1} minutes...")
        run("paperscout.fetch_papers")
    else:
        print("   all 24 papers are here")

    step("3/5 parse into chunks with paper ID and section")
    from .config import CHUNKS_FILE
    if not CHUNKS_FILE.exists():
        run("paperscout.parse", "--parser", "pymupdf")
    else:
        print("   done before")

    step("4/5 search index (embedding model is downloaded once, about 130 MB)")
    if not INDEX_DIR.exists():
        run("paperscout.index")
    else:
        print("   done before")

    step("5/5 knowledge graph")
    run("paperscout.graph", "--build")

    print(f"\nReady in {round(time.time() - t0)} seconds. Opening the demo...")
    from . import app
    app.main()


if __name__ == "__main__":
    main()
