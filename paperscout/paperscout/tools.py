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
