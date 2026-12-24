"""Download a small set of arXiv papers on one topic.

Uses the public arXiv API (export.arxiv.org) and waits 3 seconds between
requests, as the arXiv API terms of use ask.

    python -m paperscout.fetch_papers            # the exact 24 papers in data/papers.json (what we evaluated on)
    python -m paperscout.fetch_papers --search   # search arXiv again (newer papers; the eval questions may not fit)
"""
from __future__ import annotations

import argparse
import json
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

from .config import DATA_DIR, PDF_DIR

API = "https://export.arxiv.org/api/query"
NS = {"a": "http://www.w3.org/2005/Atom"}
DELAY = 3.0  # arXiv asks for at most one request every 3 seconds
HEADERS = {"User-Agent": "paperscout-student-project/0.1"}

# Topic: how LLM agents store and use memory.
DEFAULT_QUERY = '(ti:memory OR ti:memories) AND (abs:"LLM agent" OR abs:"LLM agents" OR abs:"language model agents" OR abs:"LLM-based agents")'


def get(url: str, **kw) -> requests.Response:
    """GET with a few retries, waiting longer each time."""
    for attempt in range(4):
        try:
            return requests.get(url, headers=HEADERS, **kw)
        except requests.ConnectionError:
            if attempt == 3:
                raise
            time.sleep(DELAY * (attempt + 2))


def search(query: str, max_results: int) -> list[dict]:
    params = {
        "search_query": query,
        "start": 0,
        "max_results": max_results,
        "sortBy": "relevance",
        "sortOrder": "descending",
    }
    r = get(API, params=params, timeout=60)
    r.raise_for_status()
    root = ET.fromstring(r.text)
    papers = []
    for e in root.findall("a:entry", NS):
        full_id = e.findtext("a:id", namespaces=NS).rsplit("/abs/", 1)[-1]
        arxiv_id = full_id.split("v")[0] if "v" in full_id else full_id
        papers.append(
            {
                "paper_id": arxiv_id,
                "title": " ".join(e.findtext("a:title", namespaces=NS).split()),
                "authors": [a.findtext("a:name", namespaces=NS) for a in e.findall("a:author", NS)],
                "published": e.findtext("a:published", namespaces=NS)[:10],
                "summary": " ".join(e.findtext("a:summary", namespaces=NS).split()),
                "url": f"https://arxiv.org/abs/{arxiv_id}",
                "pdf_url": f"https://arxiv.org/pdf/{arxiv_id}",
            }
        )
    return papers


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--query", default=DEFAULT_QUERY)
    ap.add_argument("--max", type=int, default=24)
    ap.add_argument("--search", action="store_true", help="search arXiv again instead of using data/papers.json")
    args = ap.parse_args()

    PDF_DIR.mkdir(parents=True, exist_ok=True)
    listed = DATA_DIR / "papers.json"
    if listed.exists() and not args.search:
        papers = json.loads(listed.read_text(encoding="utf-8"))
        print(f"downloading the {len(papers)} papers listed in {listed.name}")
    else:
        # Ask for extra and keep papers with modern IDs (2007 on, like 2401.01234): old IDs such as
        # physics/9708012 have a slash and are mostly scans without usable text.
        found = search(args.query, args.max * 2)
        papers = [p for p in found if re.fullmatch(r"\d{4}\.\d{4,5}", p["paper_id"])][: args.max]
        print(f"arXiv returned {len(found)} papers; using {len(papers)}")
    for p in papers:
        out = PDF_DIR / f"{p['paper_id']}.pdf"
        if out.exists():
            continue
        time.sleep(DELAY)
        r = get(p["pdf_url"], timeout=120)
        if r.ok and r.content[:4] == b"%PDF":
            out.write_bytes(r.content)
            print(f"  got {p['paper_id']}  {p['title'][:70]}")
        else:
            print(f"  skipped {p['paper_id']} (HTTP {r.status_code})")
    kept = [p for p in papers if (PDF_DIR / f"{p['paper_id']}.pdf").exists()]
    (DATA_DIR / "papers.json").write_text(json.dumps(kept, indent=2), encoding="utf-8")
    print(f"saved {len(kept)} papers to {PDF_DIR}")


if __name__ == "__main__":
    main()
