"""Paper collections: the default one (the 24 papers we evaluated on) and any new ones built on another topic.

Each collection is a folder with its own papers, chunks, index and knowledge graph:
    data/                          the default collection (memory in LLM agents)
    data/collections/<name>/       a collection on another topic, built from the website or with:

    python -m paperscout.library "retrieval augmented generation evaluation" --papers 15
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import config

DEFAULT_DIR = config.ROOT / "data"
COLLECTIONS_DIR = DEFAULT_DIR / "collections"
DEFAULT_TOPIC = "memory in LLM agents"
INFO = "collection.json"


def info(path: Path) -> dict:
    f = path / INFO
    if f.exists():
        return json.loads(f.read_text(encoding="utf-8"))
    return {"name": "Default collection", "topic": DEFAULT_TOPIC, "default": True}


def topic() -> str:
    """The topic of the collection in use; the agents' instructions name it."""
    return info(config.DATA_DIR).get("topic", DEFAULT_TOPIC)


def current_id() -> str:
    return "default" if config.DATA_DIR.resolve() == DEFAULT_DIR.resolve() else config.DATA_DIR.name


def _dir(cid: str) -> Path:
    return DEFAULT_DIR if cid == "default" else COLLECTIONS_DIR / cid


def _count(path: Path) -> int:
    f = path / "papers.json"
    return len(json.loads(f.read_text(encoding="utf-8"))) if f.exists() else 0


def list_all() -> list[dict]:
    out = [{"id": "default", **info(DEFAULT_DIR), "papers": _count(DEFAULT_DIR), "ready": True}]
    if COLLECTIONS_DIR.exists():
        for d in sorted(COLLECTIONS_DIR.iterdir()):
            if (d / INFO).exists():
                ready = (d / f"qdrant-{config.PARSER}").exists() and (d / f"graph.{config.PARSER}.json").exists()
                out.append({"id": d.name, **info(d), "papers": _count(d), "ready": ready})
    return out


def use(cid: str) -> dict:
    """Point every part of the system at another collection's folder (in this process)."""
    from . import fetch_papers, graph, index, parse, tools

    path = _dir(cid)
    if not path.exists():
        raise ValueError(f"no collection '{cid}'")
    try:  # the local index holds a lock on its folder: release it before switching
        index.client().close()
    except Exception:  # noqa: BLE001
        pass
    for cache in (index.client, index._bm25, tools.papers, graph.load):
        cache.cache_clear()
    config.DATA_DIR = path
    config.PDF_DIR = path / "pdfs"
    config.PARSED_DIR = path / "parsed"
    config.CHUNKS_FILE = path / f"chunks.{config.PARSER}.jsonl"
    config.INDEX_DIR = path / f"qdrant-{config.PARSER}"
    for mod, names in ((index, ("CHUNKS_FILE", "INDEX_DIR")), (tools, ("DATA_DIR", "PARSED_DIR")),
                       (fetch_papers, ("DATA_DIR", "PDF_DIR")), (parse, ("DATA_DIR", "PARSED_DIR", "PDF_DIR"))):
        for n in names:
            setattr(mod, n, getattr(config, n))
    tools.LIVE_FILE = path / "live_papers.json"
    graph.GRAPH_FILE = path / f"graph.{config.PARSER}.json"
    graph.LIVE_CHUNKS = path / "live_chunks.jsonl"
    return {"id": cid, **info(path), "papers": _count(path)}


# ---------- building a new collection ----------

BUILD = {"running": False, "step": "", "log": [], "error": None, "id": None}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "collection"


def arxiv_query(text: str, want: int) -> str:
    """The user's words as an arXiv query: the exact phrase if that finds enough papers, else all the words."""
    from .fetch_papers import search

    if ":" in text:  # already an arXiv query, e.g. ti:"graph neural network"
        return text
    phrase = f'all:"{text.strip()}"'
    if sum(bool(re.fullmatch(r"\d{4}\.\d{4,5}", h["paper_id"])) for h in search(phrase, want * 2)) >= want:
        return phrase
    time.sleep(3)  # arXiv API terms
    return " AND ".join(f"all:{w}" for w in re.findall(r"[A-Za-z0-9\-]+", text) if len(w) > 2)


def build(text: str, n: int = 15, name: str | None = None) -> str:
    """Fetch n papers on a topic, parse, index and graph them in a new collection folder. Blocks until done."""
    cid = slug(name or text)
    path = COLLECTIONS_DIR / cid
    path.mkdir(parents=True, exist_ok=True)
    (path / INFO).write_text(json.dumps({"name": name or text, "topic": text, "created": time.strftime("%Y-%m-%d")},
                                        indent=2), encoding="utf-8")
    env = {**os.environ, "PAPERSCOUT_DATA": str(path), "PYTHONIOENCODING": "utf-8"}
    BUILD.update(running=True, error=None, log=[], id=cid)

    def step(title: str, *args: str) -> None:
        BUILD["step"] = title
        BUILD["log"].append(title)
        r = subprocess.run([sys.executable, "-m", *args], cwd=config.ROOT, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        tail = [l for l in (r.stdout + r.stderr).splitlines() if l.strip()][-3:]
        BUILD["log"] += ["   " + l[:160] for l in tail]
        if r.returncode != 0:
            raise RuntimeError(f"{title} failed: {tail[-1] if tail else r.returncode}")

    try:
        BUILD["step"] = "Searching arXiv"
        BUILD["log"].append(f"Searching arXiv for: {text}")
        q = arxiv_query(text, n)
        step(f"Downloading {n} papers (3 seconds apart, as the arXiv API asks)",
             "paperscout.fetch_papers", "--search", "--query", q, "--max", str(n))
        if _count(path) == 0:
            raise RuntimeError("arXiv found no papers for this topic; try other words")
        step("Parsing into chunks with paper ID and section", "paperscout.parse", "--parser", "pymupdf")
        step("Building the search index", "paperscout.index")
        step("Building the knowledge graph", "paperscout.graph", "--build")
        BUILD["step"] = "Done"
        BUILD["log"].append(f"Ready: {_count(path)} papers")
    except Exception as e:  # noqa: BLE001
        BUILD["error"] = str(e)
        BUILD["step"] = "Failed"
    finally:
        BUILD["running"] = False
    return cid


def build_in_background(text: str, n: int, name: str | None = None) -> None:
    if BUILD["running"]:
        raise RuntimeError("a collection is already being built")
    threading.Thread(target=build, args=(text, n, name), daemon=True).start()


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("topic")
    ap.add_argument("--papers", type=int, default=15)
    ap.add_argument("--name")
    a = ap.parse_args()
    cid = build(a.topic, a.papers, a.name)
    print("\n".join(BUILD["log"]))
    print("error:" if BUILD["error"] else "collection:", BUILD["error"] or cid)
