"""A knowledge graph of the paper collection, built in code (no LLM calls), so the same papers always give the same graph.

Nodes
  paper    one per indexed paper (title, short names such as "H-MEM")
  entity   a named thing the papers talk about: a benchmark (LoCoMo), a method or system (MemGPT, A-MEM),
           a dataset (HotpotQA), a model (GPT-4o)
Edges
  paper --mentions--> entity     with the chunks where it is mentioned (the evidence)
  paper --refers_to--> paper     when one indexed paper names another (an entity that is another paper's name)

Finding where something lives is deterministic: normalize the name, look it up; if it is not a node, say so and
offer the closest node names and the papers a passage search points to. The agent uses that answer to try again.

    python -m paperscout.graph LoCoMo
"""
from __future__ import annotations

import difflib
import json
import re
import sys
from collections import Counter, defaultdict
from functools import lru_cache

from . import index
from .config import DATA_DIR, PARSER

GRAPH_FILE = DATA_DIR / f"graph.{PARSER}.json"
LIVE_CHUNKS = DATA_DIR / "live_chunks.jsonl"

# Names: inner capitals (LoCoMo, MemGPT, HotpotQA), letters+digits/hyphens (A-MEM, Memory-R1, GPT-4o), or long acronyms.
NAME = re.compile(r"\b(?:[A-Z][a-z]+(?:[A-Z][A-Za-z0-9]*)+|[A-Z][A-Za-z]*-[A-Z0-9][A-Za-z0-9]*(?:-[A-Za-z0-9]+)*"
                  r"|[A-Z][A-Za-z]*[0-9][A-Za-z0-9.\-]*|[A-Z]{4,}[a-z]?)\b")
# Words that match the pattern but name nothing a researcher would look up.
GENERIC = {"llm", "llms", "ai", "rag", "qa", "json", "api", "apis", "gpu", "gpus", "id", "ids", "cl", "em", "rl", "sr",
           "cr", "kg", "kv", "kl", "mlp", "sql", "mb", "ttl", "rtx", "topk", "nvidia", "openai", "not", "only", "update",
           "delete", "correct", "true", "false", "none", "yes", "note", "figure", "table", "appendix", "section", "user",
           "system", "assistant", "input", "output", "query", "answer", "step", "task", "memory", "agent", "prompt",
           "llmbased", "rlbased", "llmdriven", "gpt", "ehr", "html", "url", "urls", "pdf", "csv", "faiss", "github"}


def norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _is_name(tok: str) -> bool:
    n = norm(tok)
    if len(n) < 3 or n in GENERIC or re.fullmatch(r"rq\d+|[a-z]\d*", n):
        return False
    parts = tok.split("-")
    # "Self-Evolving", "Long-Term", "Multi-Hop", "LLM-based": ordinary hyphenated words, not names
    if len(parts) > 1 and all(re.fullmatch(r"[A-Z]?[a-z]+|LLM|RL", p) for p in parts):
        return False
    return True


def all_chunks() -> list[dict]:
    chunks = index.load_chunks()
    if LIVE_CHUNKS.exists():
        chunks += [json.loads(l) for l in LIVE_CHUNKS.read_text(encoding="utf-8").splitlines() if l.strip()]
    return chunks


def build(chunks: list[dict] | None = None) -> dict:
    from . import tools

    chunks = chunks if chunks is not None else all_chunks()
    papers = tools.all_papers()
    alias_of = {}  # normalized short name -> paper id
    for pid, p in papers.items():
        for a in tools.aliases(p):
            alias_of[norm(a)] = pid

    ent_chunks: dict[str, list[str]] = defaultdict(list)
    variants: dict[str, Counter] = defaultdict(Counter)
    for c in chunks:
        for tok in set(NAME.findall(c["text"])):
            if _is_name(tok) and not (tok.isalpha() and tok.isupper() and norm(tok) not in alias_of):
                ent_chunks[norm(tok)].append(c["chunk_id"])
                variants[norm(tok)][tok] += 1
    # keep names that occur in at least 2 chunks, or that are some indexed paper's name
    by_id = {c["chunk_id"]: c for c in chunks}
    entities = {}
    for n, ids in ent_chunks.items():
        if len(ids) < 2 and n not in alias_of:
            continue
        per_paper = Counter(by_id[i]["paper_id"] for i in ids)
        entities[n] = {"name": variants[n].most_common(1)[0][0], "is_paper": alias_of.get(n),
                       "papers": dict(per_paper), "chunks": ids}
    refers = defaultdict(set)  # paper -> other indexed papers it names
    for n, e in entities.items():
        if e["is_paper"]:
            for pid in e["papers"]:
                if pid != e["is_paper"]:
                    refers[pid].add(e["is_paper"])
    g = {"parser": PARSER, "entities": entities, "alias_of": alias_of,
         "refers": {k: sorted(v) for k, v in refers.items()},
         "papers": {pid: {"title": p["title"]} for pid, p in papers.items()}}
    GRAPH_FILE.write_text(json.dumps(g), encoding="utf-8")
    load.cache_clear()
    return g


@lru_cache(maxsize=1)
def load() -> dict:
    if not GRAPH_FILE.exists():
        return build()
    return json.loads(GRAPH_FILE.read_text(encoding="utf-8"))


def add_paper_chunks(chunks: list[dict]) -> None:
    """A paper was added while answering: keep its chunks and rebuild the graph so it becomes nodes and edges."""
    with LIVE_CHUNKS.open("a", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c) + "\n")
    build()


def reset_live() -> None:
    LIVE_CHUNKS.unlink(missing_ok=True)
    build()


def _chunk_index() -> dict[str, dict]:
    return {c["chunk_id"]: c for c in all_chunks()}


def _sentence(text: str, name: str) -> str:
    """The best sentence in a chunk that names the entity: real prose, not figure or table text."""
    best, score = "", -1
    for sent in re.split(r"(?<=[.!?])\s+", text):
        if norm(name) not in norm(sent) or sent.lstrip().lower().startswith("arxiv"):
            continue
        words = re.findall(r"[a-z]{3,}", sent.lower())
        sc = min(len(words), 30) - 3 * len(re.findall(r"\d+\.\d+|\d{2,}", sent))
        if sc > score:
            best, score = sent.strip()[:300], sc
    return best


# ---------- the three graph tools the agent uses ----------

def lookup(name: str) -> dict:
    """Where does this name live? Deterministic: exact node match. If there is none, give the agent something to try next."""
    g = load()
    n = norm(name)
    if n in g["entities"]:
        e = g["entities"][n]
        return {"found": True, "node": e["name"], "type": "paper name" if e["is_paper"] else "entity",
                "is_indexed_paper": e["is_paper"],
                "mentioned_in": sorted(e["papers"].items(), key=lambda x: -x[1]),
                "n_papers": len(e["papers"])}
    if n in g["alias_of"]:
        pid = g["alias_of"][n]
        return {"found": True, "node": name, "type": "paper", "paper_id": pid, "title": g["papers"][pid]["title"],
                "named_by": [p for p, refs in g["refers"].items() if pid in refs]}
    # Not a node. Feedback for the next step: close names, and where a passage search lands.
    names = list(g["entities"])
    close = difflib.get_close_matches(n, names, n=5, cutoff=0.75)
    for w in re.findall(r"[A-Za-z0-9\-]{3,}", name):
        close += difflib.get_close_matches(norm(w), names, n=3, cutoff=0.8)
    close += [e for e in names if len(e) >= 5 and e in n]
    close = sorted(set(close), key=lambda c: -len(g["entities"][c]["papers"]))[:5]
    hits = index.hybrid_search(name, 5)
    return {"found": False, "did_you_mean": [g["entities"][c]["name"] for c in close],
            "passage_search_points_to": sorted({h["paper_id"] for h in hits}),
            "hint": "Not in the graph. Try a name from did_you_mean, read the papers passage search points to, "
                    "or, if it is a paper that is not indexed, use find_on_arxiv then add_paper."}


def neighbors(name: str, limit: int = 15) -> dict:
    """What a node is connected to. For an entity: the papers that mention it, each with the sentence that does.
    For a paper: what it mentions most, and which indexed papers it names or is named by."""
    g = load()
    n = norm(name)
    if n in g["alias_of"] and (n not in g["entities"] or g["entities"][n]["is_paper"]):
        pid = g["alias_of"][n]
    elif re.fullmatch(r"\d{4}\.\d{4,5}", name.strip()):
        pid = name.strip()
    else:
        pid = None
    if pid:
        ents = sorted(((e["papers"][pid], e["name"]) for e in g["entities"].values() if pid in e["papers"]),
                      reverse=True)[:limit]
        return {"paper_id": pid, "title": g["papers"].get(pid, {}).get("title", ""),
                "mentions": [name for _, name in ents], "names_papers": g["refers"].get(pid, []),
                "named_by": [p for p, refs in g["refers"].items() if pid in refs]}
    if n not in g["entities"]:
        return lookup(name)
    e = g["entities"][n]
    chunks = _chunk_index()
    out = []
    for pid, cnt in sorted(e["papers"].items(), key=lambda x: -x[1])[:limit]:
        best = max(((chunks[i], _sentence(chunks[i]["text"], e["name"])) for i in e["chunks"]
                    if chunks.get(i, {}).get("paper_id") == pid), key=lambda x: len(x[1]))
        c, sent = best
        out.append({"paper_id": pid, "title": c["title"], "mentions": cnt, "section": c["section"],
                    "text": sent or c["text"][:250]})
    return {"node": e["name"], "papers": out, "n_papers": len(e["papers"])}


def evidence(name: str, paper_id: str | None = None, query: str = "", k: int = 4) -> list[dict]:
    """The chunks on an edge: where a paper (or any paper) talks about the entity, best matches to the query first."""
    g = load()
    e = g["entities"].get(norm(name))
    if not e:
        return [{"error": f"'{name}' is not a node; call graph_lookup first"}]
    chunks = _chunk_index()
    cands = [chunks[i] for i in e["chunks"] if i in chunks and (not paper_id or chunks[i]["paper_id"] == paper_id)]
    words = set(re.findall(r"[a-z0-9]+", query.lower()))
    cands.sort(key=lambda c: -len(words & set(re.findall(r"[a-z0-9]+", c["text"].lower()))))
    return [{"paper_id": c["paper_id"], "title": c["title"], "section": c["section"], "text": c["text"][:900]}
            for c in cands[:k]]


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--build":
        g = build()
        print(f"{len(g['papers'])} papers, {len(g['entities'])} entities, "
              f"{sum(len(e['papers']) for e in g['entities'].values())} paper-entity edges, "
              f"{sum(len(v) for v in g['refers'].values())} paper-paper edges -> {GRAPH_FILE}")
    else:
        print(json.dumps(neighbors(" ".join(sys.argv[1:]) or "LoCoMo"), indent=1)[:3000])
