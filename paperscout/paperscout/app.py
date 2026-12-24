"""PaperScout web demo: ask questions with any version side by side, add papers on your own topic, explore the
knowledge graph and browse the evaluation results.

    python -m paperscout.app            # http://127.0.0.1:8000
"""
from __future__ import annotations

import csv
import json
import os
import threading
import webbrowser
from pathlib import Path

import requests
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import library, graph, llm, tools
from .config import DATA_DIR, ROOT

WEB = Path(__file__).resolve().parent / "web"
EVALS = ROOT / "evals"
LOCK = threading.Lock()  # the local Qdrant index and the GPU take one question at a time

VERSIONS = {
    "baseline": ("Baseline: plain RAG", "One retrieval, one answer with references.", "paperscout.baseline"),
    "solution_a": ("A: corrective workflow", "Grades what it retrieved, rewrites the query once, falls back to arXiv.",
                   "paperscout.solution_a_corrective"),
    "solution_b": ("B: tool-calling agent", "The LLM picks each step: search, read a section, search arXiv. Max 5 calls.",
                   "paperscout.solution_b_agent"),
    "solution_c": ("C: router + guarded agent", "Easy questions to plain RAG; comparisons and missing papers to an agent "
                   "that must read every paper it is asked about.", "paperscout.solution_c_router_agent"),
    "solution_d": ("D: C + graph RAG", "Adds a knowledge graph for 'which papers ...' questions across the collection.",
                   "paperscout.solution_d_graph_agent"),
}
PRESETS = {
    "ollama": {"base_url": "http://localhost:11434/v1", "model": "qwen2.5:7b", "needs_key": False},
    "openrouter": {"base_url": "https://openrouter.ai/api/v1", "model": "qwen/qwen-2.5-7b-instruct", "needs_key": True},
    "openai": {"base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini", "needs_key": True},
    "groq": {"base_url": "https://api.groq.com/openai/v1", "model": "llama-3.1-8b-instant", "needs_key": True},
}

app = FastAPI(title="PaperScout")


def _runner(name: str):
    import importlib

    return importlib.import_module(VERSIONS[name][2]).run


# ---------- status and settings ----------

def _llm_check() -> dict:
    s = llm.SETTINGS
    try:
        r = requests.get(s["base_url"].rstrip("/") + "/models",
                         headers={"Authorization": f"Bearer {s['api_key']}"}, timeout=5)
        if not r.ok:
            return {"ok": False, "error": f"HTTP {r.status_code}: {r.text[:200]}"}
        ids = [m.get("id") for m in r.json().get("data", [])]
        if ids and s["model"] not in ids and "openrouter" not in s["base_url"]:
            return {"ok": False, "error": f"model '{s['model']}' not found. Available: {', '.join(ids[:12])}"}
        return {"ok": True}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)[:200]}


@app.get("/api/local-models")
def local_models():
    """Models installed in a local Ollama, for the model picker. Empty if Ollama is not running."""
    try:
        r = requests.get("http://localhost:11434/api/tags", timeout=3)
        return [{"name": m["name"], "gb": round(m.get("size", 0) / 1e9, 1)} for m in r.json().get("models", [])]
    except Exception:  # noqa: BLE001
        return []


@app.get("/api/status")
def status():
    g = graph.load()
    s = llm.SETTINGS
    key = s["api_key"]
    return {"papers": len(tools.papers()), "added_papers": len(tools.live_papers()),
            "collection": {"id": library.current_id(), **library.info(library.config.DATA_DIR)},
            "graph": {"entities": len(g["entities"]), "papers": len(g["papers"])},
            "llm": {"base_url": s["base_url"], "model": s["model"],
                    "key": (key[:4] + "..." + key[-4:]) if len(key) > 12 else ("set" if key not in ("", "none", "ollama") else "not needed"),
                    **_llm_check()},
            "presets": PRESETS}


class Settings(BaseModel):
    base_url: str
    model: str
    api_key: str = ""
    save: bool = True


@app.post("/api/settings")
def settings(s: Settings):
    if s.api_key.strip():
        key = s.api_key
    elif "localhost" in s.base_url or "127.0.0.1" in s.base_url:
        key = "ollama"
    else:
        key = llm.SETTINGS["api_key"]  # keep the key already set
    llm.configure(s.base_url.strip(), key.strip(), s.model.strip())
    check = _llm_check()
    if s.save and check["ok"]:
        env = ROOT / ".env"
        lines = [l for l in (env.read_text(encoding="utf-8").splitlines() if env.exists() else [])
                 if not l.startswith(("LLM_BASE_URL=", "LLM_API_KEY=", "LLM_MODEL="))]
        lines += [f"LLM_BASE_URL={s.base_url.strip()}", f"LLM_API_KEY={key.strip()}", f"LLM_MODEL={s.model.strip()}"]
        env.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return check


# ---------- asking ----------

@app.get("/api/versions")
def versions():
    return [{"id": k, "name": v[0], "about": v[1]} for k, v in VERSIONS.items()]


@app.get("/api/examples")
def examples():
    out = []
    if library.current_id() != "default":  # the example questions are about the default collection's papers
        return out
    for f, label in (("questions.jsonl", None), ("fresh.jsonl", "held-out"), ("graph.jsonl", None)):
        p = EVALS / f
        if p.exists():
            for l in p.read_text(encoding="utf-8").splitlines():
                if l.strip():
                    q = json.loads(l)
                    out.append({"id": q["id"], "type": label or q["type"], "question": q["question"],
                                "expected": q.get("expected_answer", "")})
    return out


class Ask(BaseModel):
    question: str
    version: str


@app.post("/api/ask")
def ask(a: Ask):
    if a.version not in VERSIONS:
        raise HTTPException(400, "unknown version")
    if not a.question.strip():
        raise HTTPException(400, "empty question")
    with LOCK:
        try:
            r = _runner(a.version)(a.question.strip())
        except Exception as e:  # noqa: BLE001
            return {"version": a.version, "error": str(e)[:500]}
    trace = r.get("trace") or r.get("steps") or []
    return {"version": a.version, "answer": r.get("answer", ""), "references": r.get("references", []),
            "trace": trace, "route": r.get("route"), "lane": r.get("lane"), "tokens": r.get("tokens", 0),
            "seconds": r.get("seconds", 0), "llm_calls": r.get("llm_calls", 0),
            "dropped_citations": r.get("dropped_citations", [])}


# ---------- papers: browse, search arXiv, add your own ----------

@app.get("/api/papers")
def papers():
    live = tools.live_papers()
    return [{"paper_id": pid, "title": p["title"], "url": p.get("url", f"https://arxiv.org/abs/{pid}"),
             "added": pid in live} for pid, p in tools.all_papers().items()]


@app.get("/api/arxiv")
def arxiv(q: str):
    from .fetch_papers import search

    with LOCK:
        hits = search(q if ":" in q else " AND ".join(f"all:{w}" for w in q.split()), 10)
    have = tools.all_papers()
    return [{"paper_id": h["paper_id"], "title": h["title"], "published": h["published"], "url": h["url"],
             "abstract": h["summary"][:400], "in_collection": h["paper_id"] in have} for h in hits]


class Add(BaseModel):
    arxiv_id: str


@app.post("/api/papers/add")
def add(a: Add):
    with LOCK:
        return tools.add_paper(a.arxiv_id)


@app.post("/api/papers/reset")
def reset():
    with LOCK:
        tools.reset_live()
    return {"ok": True}


# ---------- collections: the default one, or a new one on another topic ----------

@app.get("/api/collections")
def collections():
    return {"current": library.current_id(), "all": library.list_all(), "build": library.BUILD}


class NewCollection(BaseModel):
    topic: str
    papers: int = 15
    name: str = ""


@app.post("/api/collections/build")
def collection_build(c: NewCollection):
    if not c.topic.strip():
        raise HTTPException(400, "give a topic")
    try:
        library.build_in_background(c.topic.strip(), max(5, min(c.papers, 30)), c.name.strip() or None)
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    return library.BUILD


class Use(BaseModel):
    id: str


@app.post("/api/collections/use")
def collection_use(u: Use):
    with LOCK:
        try:
            return library.use(u.id)
        except ValueError as e:
            raise HTTPException(404, str(e))


# ---------- knowledge graph ----------

@app.get("/api/graph/top")
def graph_top(n: int = 40):
    g = graph.load()
    top = sorted(g["entities"].values(), key=lambda e: -len(e["papers"]))[:n]
    return [{"name": e["name"], "papers": len(e["papers"]), "is_paper": e["is_paper"]} for e in top]


@app.get("/api/graph/network")
def graph_network(min_papers: int = 3, max_entities: int = 60):
    """Nodes and edges for drawing: every paper, the entities shared by at least `min_papers` papers, and the links."""
    g = graph.load()
    allp = tools.all_papers()
    live = tools.live_papers()
    nodes, edges = [], []
    for pid, p in g["papers"].items():
        title = p["title"]
        head, _, rest = title.partition(":")
        if rest and len(head.split()) <= 3 and head.strip().lower() != "position":
            label = head.strip()                      # "H-MEM", "Evo-Memory", "PM-Bench"
        else:
            names = sorted(tools.aliases(allp.get(pid, {"title": title})), key=len)
            words = (rest or title).split()
            label = names[0] if names else " ".join(words[:4]) + ("…" if len(words) > 4 else "")
        nodes.append({"id": pid, "kind": "paper", "label": label, "title": p["title"], "added": pid in live})
    ents = [e for e in g["entities"].values() if len(e["papers"]) >= min_papers and not e["is_paper"]]
    ents = sorted(ents, key=lambda e: -len(e["papers"]))[:max_entities]
    for e in ents:
        eid = "e:" + graph.norm(e["name"])
        nodes.append({"id": eid, "kind": "entity", "label": e["name"], "papers": len(e["papers"])})
        for pid, cnt in e["papers"].items():
            if pid in g["papers"]:
                edges.append({"source": pid, "target": eid, "weight": cnt, "kind": "mentions"})
    for pid, refs in g["refers"].items():
        for other in refs:
            edges.append({"source": pid, "target": other, "weight": 3, "kind": "names"})
    return {"nodes": nodes, "edges": edges,
            "totals": {"papers": len(g["papers"]), "entities": len(g["entities"]),
                       "edges": sum(len(e["papers"]) for e in g["entities"].values())}}


@app.get("/api/graph")
def graph_node(name: str):
    import re as _re
    if _re.fullmatch(r"\d{4}\.\d{4,5}", name.strip()):
        pid = name.strip()
        return {"lookup": {"found": True, "type": "paper", "paper_id": pid}, "neighbors": graph.neighbors(pid)}
    look = graph.lookup(name)
    if not look.get("found"):
        return {"lookup": look}
    return {"lookup": look, "neighbors": graph.neighbors(name)}


# ---------- evaluation results ----------

def _scores() -> dict:
    f = EVALS / "scores.csv"
    if not f.exists():
        return {}
    out = {}
    with f.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            out[(row.get("id"), row.get("approach"))] = {"score": row.get("label"), "note": row.get("note")}
    return out


@app.get("/api/results")
def results():
    scores = _scores()
    sets = {"questions": ("The 12 questions", EVALS / "results", "questions.jsonl"),
            "fresh": ("6 held-out questions", EVALS / "results" / "fresh", "fresh.jsonl"),
            "graph": ("6 'which papers' questions", EVALS / "results" / "graph", "graph.jsonl")}
    out = []
    for key, (label, folder, qfile) in sets.items():
        qs = [json.loads(l) for l in (EVALS / qfile).read_text(encoding="utf-8").splitlines() if l.strip()]
        per_version = {}
        for v in VERSIONS:
            f = folder / f"{v}.json"
            if f.exists():
                per_version[v] = {r["id"]: r for r in json.loads(f.read_text(encoding="utf-8"))}
        rows = []
        for v, rs in per_version.items():
            vals = list(rs.values())
            hits = [r["paper_hit"] for r in vals if r.get("paper_hit") is not None]
            rec = [r["recall"] for r in vals if r.get("recall") is not None]
            sc = [scores.get((r["id"], v), {}).get("score") for r in vals]
            rows.append({"version": v, "name": VERSIONS[v][0], "n": len(vals),
                         "paper_hit": f"{sum(hits)}/{len(hits)}" if hits else "-",
                         "recall": round(100 * sum(rec) / len(rec)) if rec and key == "graph" else None,
                         "correct": sc.count("correct") if any(sc) else None,
                         "partial": sc.count("partial") if any(sc) else None,
                         "wrong": sc.count("wrong") if any(sc) else None,
                         "tokens": round(sum(r.get("tokens", 0) for r in vals) / max(len(vals), 1)),
                         "seconds": round(sum(r.get("seconds", 0) for r in vals) / max(len(vals), 1), 1)})
        questions = [{"id": q["id"], "type": q["type"], "question": q["question"],
                      "expected": q.get("expected_answer", ""),
                      "answers": {v: {"answer": rs[q["id"]].get("answer", ""),
                                      "refs": [x["paper_id"] for x in rs[q["id"]].get("references", [])],
                                      "hit": rs[q["id"]].get("paper_hit"), "recall": rs[q["id"]].get("recall"),
                                      "tokens": rs[q["id"]].get("tokens"), "seconds": rs[q["id"]].get("seconds"),
                                      "score": scores.get((q["id"], v), {}).get("score"),
                                      "note": scores.get((q["id"], v), {}).get("note")}
                                  for v, rs in per_version.items() if q["id"] in rs}} for q in qs]
        out.append({"set": key, "label": label, "rows": rows, "questions": questions})
    return out


# ---------- page ----------

@app.get("/")
def index():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-store"})


def main() -> None:
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    if os.getenv("NO_BROWSER") != "1":
        threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()
    print(f"PaperScout demo on http://127.0.0.1:{port}  (Ctrl+C to stop)")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
