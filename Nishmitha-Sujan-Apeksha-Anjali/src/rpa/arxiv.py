"""arXiv access that follows the API terms of use.

https://info.arxiv.org/help/api/tou.html asks for no more than one request every three seconds over a
single connection. The throttle below is shared by every client in the process, repeats are served from
a disk cache, and a refusal is retried with growing pauses before giving up.
"""

import hashlib
import json
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

import httpx
from defusedxml import ElementTree

from .models import PaperMeta

API_URL = "https://export.arxiv.org/api/query"
PDF_URL = "https://export.arxiv.org/pdf/{id}"
# arXiv's own bulk-data bucket: https://info.arxiv.org/help/bulk_data.html
BUCKET_LIST = "https://storage.googleapis.com/storage/v1/b/arxiv-dataset/o"
BUCKET_FILE = "https://storage.googleapis.com/arxiv-dataset/{name}"
USER_AGENT = "rpa-research-assistant/0.1"

_NEW_ID = re.compile(r"(?<![\d.])(\d{4}\.\d{4,5})(?:v\d+)?(?![\d])")
_OLD_ID = re.compile(r"\b([a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?\b")
_ATOM = {"a": "http://www.w3.org/2005/Atom"}


class ArxivUnavailable(RuntimeError):
    """arXiv could not be reached or refused the request."""


class PaperNotAvailable(RuntimeError):
    """The paper has no usable PDF."""


def find_ids(text: str) -> list[str]:
    """Every arXiv ID in some text, without version suffixes, in order of appearance."""
    return list(dict.fromkeys(_NEW_ID.findall(text) + _OLD_ID.findall(text)))


def normalise_id(text: str) -> str:
    ids = find_ids(text.strip())
    if len(ids) != 1:
        raise ValueError(f"not an arXiv ID: {text!r}")
    return ids[0]


class Throttle:
    """Allows one caller through at a time, at least `interval` seconds apart."""

    def __init__(
        self, interval: float, clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep
    ):
        self.interval, self._clock, self._sleep = interval, clock, sleep
        self._lock = threading.Lock()
        self._last = float("-inf")

    def __enter__(self) -> None:
        self._lock.acquire()
        wait = self._last + self.interval - self._clock()
        if wait > 0:
            self._sleep(wait)

    def __exit__(self, *_: object) -> None:
        self._last = self._clock()
        self._lock.release()


_shared_throttle = Throttle(3.0)


class ArxivClient:
    def __init__(
        self,
        cache_dir: Path,
        *,
        min_interval: float = 3.0,
        cache_hours: float = 24,
        max_pdf_mb: int = 40,
        attempts: int = 3,
        http: httpx.Client | None = None,
        throttle: Throttle | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.cache_dir = cache_dir
        self.cache_s = cache_hours * 3600
        self.max_pdf_bytes = max_pdf_mb * 1024 * 1024
        self.attempts = attempts
        self._http = http or httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30, follow_redirects=True)
        self._throttle = throttle or _shared_throttle
        self._throttle.interval = max(self._throttle.interval, min_interval)
        self._sleep = sleep

    # -- search -------------------------------------------------------------------------------------

    def search(self, query: str, limit: int = 5) -> list[PaperMeta]:
        """Papers matching every meaningful word of the query; falls back to any word."""
        words = [w for w in re.findall(r"[\w-]+", query.replace('"', " ")) if w.lower() not in _STOPWORDS]
        ids = find_ids(query)
        if ids:
            return self._query({"id_list": ",".join(ids[:limit]), "max_results": str(limit)})
        if not words:
            return []
        params = {"start": "0", "max_results": str(limit), "sortBy": "relevance", "sortOrder": "descending"}
        found = self._query({"search_query": " AND ".join(f"all:{w}" for w in words[:10]), **params})
        if not found and len(words) > 1:
            found = self._query({"search_query": " OR ".join(f"all:{w}" for w in words[:10]), **params})
        return found

    def _query(self, params: dict[str, str]) -> list[PaperMeta]:
        key = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:24]
        cached = self.cache_dir / f"{key}.json"
        try:
            if self.cache_s and time.time() - cached.stat().st_mtime < self.cache_s:
                entries = json.loads(cached.read_bytes())
                if isinstance(entries, list):
                    return [PaperMeta.model_validate(p) for p in entries]
        except (FileNotFoundError, ValueError):
            pass  # Missing or corrupt cache: fetch and atomically replace it.
        papers = parse_feed(self._get(API_URL, params).content)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        _write_atomic(cached, json.dumps([p.model_dump() for p in papers]).encode())
        return papers

    def _get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        """A throttled request to arXiv itself, retried when arXiv is busy."""
        reason = ""
        for attempt in range(self.attempts):
            if attempt:
                self._sleep(5 * 2 ** (attempt - 1))
            try:
                with self._throttle:
                    r = self._http.get(url, params=params)
            except httpx.HTTPError as e:
                reason = type(e).__name__
                continue
            # arXiv has reported rate limiting both as a 429 and as a plain-text body.
            if r.status_code in (429, 500, 502, 503, 504) or r.content[:20].startswith(b"Rate exceeded"):
                reason = "rate limited" if r.status_code in (200, 429) else f"HTTP {r.status_code}"
                continue
            if r.status_code == 404:
                raise PaperNotAvailable("arXiv has no such document")
            if r.status_code >= 400:
                raise ArxivUnavailable(f"arXiv answered HTTP {r.status_code}")
            return r
        raise ArxivUnavailable(f"arXiv did not answer after {self.attempts} attempts ({reason})")

    # -- PDFs ---------------------------------------------------------------------------------------

    def download_pdf(self, paper_id: str, dest_dir: Path) -> Path:
        """Latest version of a paper. Uses arXiv's bulk bucket first, to keep load off the live site."""
        dest = dest_dir / f"{paper_id.replace('/', '_')}.pdf"
        if dest.exists():
            return dest
        content = self._from_bucket(paper_id) or self._get(PDF_URL.format(id=paper_id)).content
        if not content.startswith(b"%PDF"):
            raise PaperNotAvailable(f"{paper_id} has no PDF")
        if len(content) > self.max_pdf_bytes:
            raise PaperNotAvailable(f"{paper_id} is larger than {self.max_pdf_bytes // 1024 // 1024} MB")
        dest_dir.mkdir(parents=True, exist_ok=True)
        _write_atomic(dest, content)
        return dest

    def _from_bucket(self, paper_id: str) -> bytes | None:
        if "/" in paper_id:  # pre-2007 IDs are filed differently
            return None
        prefix = f"arxiv/arxiv/pdf/{paper_id.split('.')[0]}/{paper_id}v"
        try:
            r = self._http.get(BUCKET_LIST, params={"prefix": prefix, "fields": "items(name)"})
            names = [i["name"] for i in r.raise_for_status().json().get("items", [])]
            if not names:
                return None
            latest = max(names, key=lambda n: int(n.rsplit("v", 1)[1].removesuffix(".pdf")))
            return self._http.get(BUCKET_FILE.format(name=latest)).raise_for_status().content
        except (httpx.HTTPError, ValueError, KeyError):
            return None


def parse_feed(xml: bytes) -> list[PaperMeta]:
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as e:
        raise ArxivUnavailable("arXiv returned something that is not a feed") from e
    papers = []
    for entry in root.findall("a:entry", _ATOM):
        ids = find_ids(entry.findtext("a:id", "", _ATOM))
        if not ids:  # the API reports errors as an entry without a paper ID
            continue
        papers.append(
            PaperMeta(
                paper_id=ids[0],
                title=_clean(entry.findtext("a:title", "", _ATOM)),
                abstract=_clean(entry.findtext("a:summary", "", _ATOM)),
                authors=[_clean(a.findtext("a:name", "", _ATOM)) for a in entry.findall("a:author", _ATOM)],
                published=entry.findtext("a:published", "", _ATOM)[:10],
            )
        )
    return papers


def _clean(text: str) -> str:
    return " ".join(text.split())


def _write_atomic(path: Path, content: bytes) -> None:
    tmp = path.with_name(f"{path.name}.{threading.get_ident()}.tmp")
    tmp.write_bytes(content)
    tmp.replace(path)


_STOPWORDS = frozenset(
    "a an and are as at by for from how in into is it its of on or that the their this to via was what "
    "which with paper papers about does do did recent new".split()
)
