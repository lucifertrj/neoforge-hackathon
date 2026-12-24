"""The three tools from case study 3, as plain Python functions.

search_index(query)              -> top passages from the local index
read_section(paper_id, section)  -> the full text of one section of one paper
search_arxiv(query)              -> new papers on arXiv that are not in the index (titles + abstracts)
"""
from __future__ import annotations

import json
import re
import time
from functools import lru_cache

from . import index
from .config import DATA_DIR, PARSED_DIR, PARSER
from .parse import SKIP_SECTIONS, split_sections

MAX_SECTION_WORDS = 1200
STOP = set("how what which why when where who does do did the and for with from that this these those are was were "
           "is in on of to a an by about between paper papers their they them its it can use used using".split())


@lru_cache(maxsize=1)
def papers() -> dict[str, dict]:
    return {p["paper_id"]: p for p in json.loads((DATA_DIR / "papers.json").read_text(encoding="utf-8"))}


def _parsed(paper_id: str) -> str | None:
    for parser in (PARSER, "pymupdf", "docling"):
        f = PARSED_DIR / f"{paper_id}.{parser}.md"
        if f.exists():
            return f.read_text(encoding="utf-8")
    return None


def search_index(query: str, k: int = 5) -> list[dict]:
    return [{"paper_id": c["paper_id"], "title": c["title"], "section": c["section"],
             "score": c["score"], "text": c["text"]} for c in index.search(query, k)]


def list_sections(paper_id: str) -> list[str]:
    md = _parsed(paper_id)
    return [] if md is None else [s for s, _ in split_sections(md) if not SKIP_SECTIONS.match(s)]


def read_section(paper_id: str, section: str) -> dict:
    md = _parsed(paper_id)
    if md is None:
        return {"error": f"paper {paper_id} is not in the index. Known papers: {sorted(papers())}"}
    sections = [(s, t) for s, t in split_sections(md) if not SKIP_SECTIONS.match(s)]
    want = section.lower().strip()
    match = next((st for st in sections if st[0].lower() == want), None) or \
        next((st for st in sections if want in st[0].lower()), None)
    if match is None:
        return {"error": f"no section like '{section}'", "sections": [s for s, _ in sections][:40]}
    words = match[1].split()
    return {"paper_id": paper_id, "title": papers().get(paper_id, {}).get("title", ""), "section": match[0],
            "text": " ".join(words[:MAX_SECTION_WORDS]) + (" [...]" if len(words) > MAX_SECTION_WORDS else "")}


def search_arxiv(query: str, k: int = 5) -> list[dict]:
    from .fetch_papers import search

    # Paper and system names (MemGPT, LongMemEval, A-MEM) are the best search terms, so try those first,
    # then the plain words, getting less strict until something comes back.
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]*", query)
    names = [t for t in tokens[1:] if (any(c.isupper() for c in t[1:]) or (t[0].isupper() and t.lower() not in STOP))
             and len(t) > 2]
    words = [t for t in tokens if t.lower() not in STOP and len(t) > 2]
    attempts = []
    if names:
        attempts += [" AND ".join(f'ti:"{n}"' for n in names[:2]), " OR ".join(f'all:"{n}"' for n in names[:3])]
    attempts += [" AND ".join(f"all:{w}" for w in words[:4]), " AND ".join(f"all:{w}" for w in words[:2])]
    found = []
    for q in [a for a in attempts if a]:
        found = search(q, k)
        if found:
            break
        time.sleep(3)  # arXiv API terms: one request every 3 seconds
    return [{"paper_id": p["paper_id"], "title": p["title"], "published": p["published"], "url": p["url"],
             "in_index": p["paper_id"] in papers(), "abstract": p["summary"][:900]} for p in found]


# ---------- Solution C: tools for finding and adding papers ----------
#
# find_paper(name)        -> which indexed paper a name like "H-MEM" or "Evo-Memory" refers to
# find_on_arxiv(name)     -> the arXiv paper a name refers to, when it is not indexed (e.g. "MemGPT")
# add_paper(arxiv_id)     -> download, parse and index that paper so its sections can be read

LIVE_FILE = DATA_DIR / "live_papers.json"
GENERIC = {"llm", "llms", "rag", "asr", "asrs", "ood", "ehr", "qa", "ai", "rl", "f1", "grpo", "gpt-4o-mini", "tgt", "position", "extraction", "llm-agents"}


def live_papers() -> dict[str, dict]:
    return json.loads(LIVE_FILE.read_text(encoding="utf-8")) if LIVE_FILE.exists() else {}


def all_papers() -> dict[str, dict]:
    return {**papers(), **live_papers()}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def aliases(p: dict) -> set[str]:
    """Short names a paper goes by: the part of the title before a colon, and acronyms it defines, e.g. "(H-MEM)"."""
    names = set()
    title = p["title"]
    head = title.split(":")[0].strip() if ":" in title else ""
    if head and len(head.split()) <= 3 and head.lower() not in GENERIC:
        names.add(head)
    for a in re.findall(r"\(([A-Z][A-Za-z0-9\-]{2,})\)", p.get("summary", "")):
        if a.lower() not in GENERIC:
            names.add(a)
    for w in re.findall(r"\b([A-Z][a-z]*[A-Z0-9][A-Za-z0-9\-]*)\b", title):  # CamelCase names in the title
        if w.lower() not in GENERIC:
            names.add(w)
    # Names the abstract introduces: "we propose FluxMem", "we introduce EvoMemBench, a ..."
    for w in re.findall(r"\b(?:propose|introduce|present|call)\w*\s+(?:a\s+|an\s+|the\s+)?(?:[\w\-]+,?\s+){0,6}?"
                        r"([A-Z][a-z]*[A-Z0-9][A-Za-z0-9\-]*)", p.get("summary", "")):
        if w.lower() not in GENERIC:
            names.add(w)
    return {n for n in names if len(_norm(n)) >= 3}


def find_paper(name: str) -> list[dict]:
    """Indexed papers matching a name: exact alias first, then most title words in common."""
    want = _norm(name)
    if not want:
        return []
    found = []
    for pid, p in all_papers().items():
        if any(_norm(a) == want for a in aliases(p)):
            found.append((2.0, pid, p))
            continue
        words = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in STOP]
        title_words = set(re.findall(r"[a-z0-9]+", p["title"].lower()))
        overlap = sum(w in title_words for w in words) / max(len(words), 1)
        if len(words) >= 2 and overlap >= 0.75:
            found.append((overlap, pid, p))
    found.sort(key=lambda x: -x[0])
    return [{"paper_id": pid, "title": p["title"], "match": round(s, 2)} for s, pid, p in found[:3]]


def find_on_arxiv(name: str, k: int = 5) -> list[dict]:
    """Look a paper up by its name. Prefers titles that start with the name, then the oldest (the original)."""
    from .fetch_papers import search

    spaced = name.replace("-", " ")
    found, seen = [], set()
    for q in (f'ti:"{name}"', f'ti:"{spaced}"', " AND ".join(f"ti:{w}" for w in spaced.split())):
        for p in search(q, 25):
            if p["paper_id"] not in seen:
                seen.add(p["paper_id"])
                found.append(p)
        if found:
            break
        time.sleep(3)  # arXiv API terms
    n = _norm(name)

    def rank(p):
        head = _norm(p["title"].split(":")[0])
        return (0 if head == n else 1 if _norm(p["title"]).startswith(n) else 2, p["published"])

    found.sort(key=rank)
    return [{"paper_id": p["paper_id"], "title": p["title"], "published": p["published"], "url": p["url"],
             "in_index": p["paper_id"] in all_papers(), "abstract": p["summary"][:600]} for p in found[:k]]


def add_paper(arxiv_id: str) -> dict:
    """Download one arXiv paper, parse it (fast parser), and add it to the live index."""
    import requests

    from .fetch_papers import HEADERS, search
    from .parse import make_chunks, parse_pymupdf

    arxiv_id = arxiv_id.strip().removeprefix("arXiv:").split("v")[0]
    if arxiv_id in all_papers():
        return {"paper_id": arxiv_id, "status": "already indexed", "sections": list_sections(arxiv_id)[:30]}
    meta = search(f"id:{arxiv_id}", 1) or [{"paper_id": arxiv_id, "title": arxiv_id, "summary": "",
                                           "url": f"https://arxiv.org/abs/{arxiv_id}"}]
    meta = meta[0]
    time.sleep(3)  # arXiv API terms
    r = requests.get(f"https://arxiv.org/pdf/{arxiv_id}", headers=HEADERS, timeout=120)
    if not (r.ok and r.content[:4] == b"%PDF"):
        return {"error": f"could not download {arxiv_id} (HTTP {r.status_code})"}
    pdf = DATA_DIR / "pdfs" / f"{arxiv_id}.pdf"
    pdf.write_bytes(r.content)
    md = parse_pymupdf(pdf)
    PARSED_DIR.mkdir(parents=True, exist_ok=True)
    (PARSED_DIR / f"{arxiv_id}.pymupdf.md").write_text(md, encoding="utf-8")
    chunks = make_chunks(meta, md)
    index.add_live_chunks(chunks)
    from . import graph
    graph.add_paper_chunks(chunks)  # the new paper becomes graph nodes and edges too
    live = live_papers()
    live[arxiv_id] = {k: meta[k] for k in ("paper_id", "title", "url", "summary") if k in meta}
    LIVE_FILE.write_text(json.dumps(live, indent=2), encoding="utf-8")
    return {"paper_id": arxiv_id, "title": meta["title"], "status": f"added ({len(chunks)} chunks)",
            "sections": list_sections(arxiv_id)[:30]}


def reset_live() -> None:
    """Forget every paper added while answering, so each evaluation run starts from the same 24 papers."""
    index.reset_live()
    for pid in live_papers():
        for f in (PARSED_DIR / f"{pid}.pymupdf.md",):
            f.unlink(missing_ok=True)
    LIVE_FILE.unlink(missing_ok=True)
    from . import graph
    graph.reset_live()


def search_index_hybrid(query: str, paper_id: str | None = None, k: int = 5) -> list[dict]:
    return [{"paper_id": c["paper_id"], "title": c["title"], "section": c["section"], "text": c["text"]}
            for c in index.hybrid_search(query, k, paper_id)]
