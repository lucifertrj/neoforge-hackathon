"""Builds the local index from the corpus manifest. Safe to re-run: finished work is skipped."""

from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Future, ProcessPoolExecutor, as_completed

from .arxiv import ArxivUnavailable, PaperNotAvailable
from .config import Settings
from .library import Library
from .models import PaperMeta
from .parsing import ParseError
from .service import open_index, open_library

FAILURES = (ArxivUnavailable, PaperNotAvailable, ParseError)
_library: Library | None = None
_worker_settings: Settings | None = None


def parse_all(settings: Settings, papers: list[PaperMeta], workers: int = 1) -> Iterator[tuple[PaperMeta, str]]:
    """Downloads and parses every paper not yet on disk. Yields each paper with "" or what went wrong."""
    library = open_library(settings)
    todo = []
    for p in papers:
        if library.parsed(p):
            yield p, ""
            continue
        try:
            library.arxiv.download_pdf(p.paper_id, library.root / "pdf")  # one at a time, in this process
            todo.append(p)
        except FAILURES as e:
            yield p, str(e)
    if workers == 1:
        for p in todo:
            yield p, _parse(settings, p)
        return
    with ProcessPoolExecutor(workers) as pool:
        jobs: dict[Future[str], PaperMeta] = {pool.submit(_parse, settings, p): p for p in todo}
        for job in as_completed(jobs):
            yield jobs[job], job.result()


def _parse(settings: Settings, meta: PaperMeta) -> str:
    global _library, _worker_settings
    if _library is None or _worker_settings != settings:
        _library = open_library(settings)
        _worker_settings = settings.model_copy(deep=True)
    try:
        _library.get(meta)
        return ""
    except FAILURES as e:
        return str(e)


def index_all(settings: Settings, papers: Iterable[PaperMeta], done: Callable[[PaperMeta, int], None]) -> int:
    library, index = open_library(settings), open_index(settings)
    try:
        index.create()
        for p in papers:
            done(p, index.add(library.get(p)))
        return index.count()
    finally:
        index.client.close()
