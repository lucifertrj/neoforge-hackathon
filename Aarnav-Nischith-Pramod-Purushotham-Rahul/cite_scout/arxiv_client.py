"""Polite arXiv client: rate limit, retries with backoff, and an on-disk cache."""
from __future__ import annotations

import hashlib
import json
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict
from pathlib import Path

import requests

from .config import Settings
from .models import Paper

API = "https://export.arxiv.org/api/query"
PDF = "https://export.arxiv.org/pdf/{}"
NS = {"a": "http://www.w3.org/2005/Atom"}
ID = re.compile(r"abs/(.+?)(v\d+)?$")
ARXIV_ID = re.compile(r"^\d{4}\.\d{4,5}$|^[a-z-]+(\.[A-Z]{2})?/\d{7}$")


class ArxivError(RuntimeError):
    pass


def parse_feed(xml: str) -> list[Paper]:
    papers = []
    for entry in ET.fromstring(xml).findall("a:entry", NS):
        def get(tag: str) -> str:
            return " ".join((entry.findtext(f"a:{tag}", "", NS)).split())
        match = ID.search(get("id"))
        if match:  # an API error entry has no abs/ id
            papers.append(Paper(match.group(1), get("title"), int(get("published")[:4] or 0),
                                get("summary"), match.group(2) or ""))
    return papers


class ArxivClient:
    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.network_seconds = 0.0  # lets evals separate waiting on arXiv from thinking
        self._last = 0.0
        self._session = requests.Session()
        self._session.headers["User-Agent"] = "citescout/1.0 (student research project)"

    def _get(self, url: str, params: dict | None = None, tries: int = 4) -> requests.Response:
        start = time.perf_counter()
        problem = ""
        try:
            for attempt in range(tries):
                time.sleep(max(0.0, self.s.arxiv_delay - (time.monotonic() - self._last)))
                try:
                    r = self._session.get(url, params=params, timeout=60)
                    if r.ok:
                        return r
                    problem = f"HTTP {r.status_code}"
                    if r.status_code not in (403, 429) and r.status_code < 500:
                        break
                except requests.RequestException as e:
                    problem = type(e).__name__
                finally:
                    self._last = time.monotonic()
                if attempt < tries - 1:
                    pause = self.s.arxiv_delay * 2 ** attempt
                    if problem == "HTTP 429":  # too many requests: arXiv wants a longer break
                        asked = r.headers.get("Retry-After", "")
                        pause = min(60, int(asked) if asked.isdigit() else pause * 4)
                        print(f"arXiv is busy. Trying again in {pause:.0f} s ...", flush=True)
                    time.sleep(pause)
        finally:
            self.network_seconds += time.perf_counter() - start
        if problem == "HTTP 429":
            problem = "arXiv is limiting requests right now. Wait 15 minutes and try again"
        raise ArxivError(f"{url}: {problem}")

    def _query(self, params: dict) -> list[Paper]:
        key = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:20]
        cache = self.s.cache_dir / "arxiv" / f"{key}.json"
        if cache.exists():
            return [Paper(**p) for p in json.loads(cache.read_text(encoding="utf-8"))]
        papers = parse_feed(self._get(API, params).text)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps([asdict(p) for p in papers]), encoding="utf-8")
        return papers

    def by_ids(self, ids: list[str]) -> list[Paper]:
        return self._query({"id_list": ",".join(ids), "max_results": len(ids)})

    def search(self, query: str, max_results: int = 5, field: str = "all") -> list[Paper]:
        """Search by phrase in titles (field="ti") or by all words anywhere (field="all")."""
        words = re.findall(r"[\w.-]+", query)[:8]
        if not words:
            return []
        q = f'ti:"{" ".join(words)}"' if field == "ti" else " AND ".join(f"all:{w}" for w in words)
        return self._query({"search_query": q, "max_results": max_results, "sortBy": "relevance"})

    def find_named(self, name: str, hint: str = "") -> Paper | None:
        """Find the paper that introduced `name`, or None.

        Follow-up papers often reuse a name, so a title that starts with it wins, and
        the earliest such paper wins among those.
        """
        pool = self.search(name, 50, field="ti")
        if hint and hint.lower() != name.lower():
            pool += self.search(hint, 10)
        leads = re.compile(rf"^{re.escape(name)}\b", re.I)
        inside = re.compile(rf"(?<![\w-]){re.escape(name)}(?![\w-])", re.I)
        started = [p for p in pool if leads.search(p.title)]
        if started:
            return min(started, key=lambda p: (p.year, p.paper_id))
        return next((p for p in pool if inside.search(p.title) or inside.search(p.abstract)), None)

    def download(self, paper: Paper) -> Path:
        path = self.s.pdf_dir / f"{paper.paper_id.replace('/', '_')}.pdf"
        if path.exists():
            return path
        content = self._get(PDF.format(paper.paper_id + paper.version)).content
        if not content.startswith(b"%PDF"):
            raise ArxivError(f"{paper.paper_id}: arXiv did not return a PDF")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")  # a cut-off download never looks finished
        tmp.write_bytes(content)
        tmp.replace(path)
        return path
