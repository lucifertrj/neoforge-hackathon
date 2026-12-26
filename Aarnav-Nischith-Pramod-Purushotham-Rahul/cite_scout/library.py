"""The paper library: manifest, name lookup and the ingestion pipeline."""
from __future__ import annotations

import json
import re
from dataclasses import asdict
from difflib import SequenceMatcher

from .arxiv_client import ArxivClient, ArxivError
from .chunking import chunk_paper
from .config import Settings
from .index import Index, make_embedder
from .models import Paper, ParsedPaper
from .parsing import parse_pdf


def squash(text: str) -> str:
    """Letters and digits only, so line breaks and hyphens cannot break a match."""
    return re.sub(r"[^a-z0-9]", "", text.lower())


def load_manifest(s: Settings) -> list[Paper]:
    return [Paper(**p) for p in json.loads(s.manifest.read_text(encoding="utf-8"))]


def load_library(s: Settings) -> list[Paper]:
    """Papers that were really ingested, or the manifest before the first ingest."""
    if s.metadata_path.exists():
        return [Paper(**p) for p in json.loads(s.metadata_path.read_text(encoding="utf-8"))]
    return load_manifest(s)


def find_papers(text: str, papers: list[Paper]) -> list[tuple[int, Paper]]:
    """(position, paper) for each library paper named in the text, in reading order.

    Aliases match with exact capitals: "ReAct" is a paper and "react" is a verb.
    The longest alias wins, so "Self-RAG" is never also read as "RAG".
    """
    names = sorted(((a, p) for p in papers for a in p.aliases), key=lambda x: -len(x[0]))
    taken: list[tuple[int, int]] = []
    hits: dict[str, tuple[int, Paper]] = {}
    for alias, paper in names:
        for m in re.finditer(rf"(?<![\w-]){re.escape(alias)}(?![\w-])", text):
            if any(m.start() < end and start < m.end() for start, end in taken):
                continue
            taken.append(m.span())
            if paper.paper_id not in hits or m.start() < hits[paper.paper_id][0]:
                hits[paper.paper_id] = (m.start(), paper)
    return sorted(hits.values(), key=lambda h: h[0])


def load_parsed(s: Settings, paper_id: str) -> ParsedPaper | None:
    path = s.parsed_dir / f"{paper_id.replace('/', '_')}.json"
    return ParsedPaper.from_dict(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else None


def parse_cached(s: Settings, arxiv: ArxivClient, paper: Paper) -> ParsedPaper:
    parsed = load_parsed(s, paper.paper_id)
    if parsed and (s.pdf_parser == "auto" or parsed.parser == s.pdf_parser):
        return parsed
    parsed = parse_pdf(arxiv.download(paper), paper, s.pdf_parser)
    s.parsed_dir.mkdir(parents=True, exist_ok=True)
    path = s.parsed_dir / f"{paper.paper_id.replace('/', '_')}.json"
    path.write_text(json.dumps(parsed.to_dict()), encoding="utf-8")
    return parsed


def library_records(s: Settings, arxiv: ArxivClient, ids: list[str]) -> list[Paper]:
    """Metadata from the bundled file, so setup does not depend on the arXiv search API."""
    if s.bundled_metadata.exists():
        records = [Paper(**p) for p in json.loads(s.bundled_metadata.read_text(encoding="utf-8"))]
        if set(ids) <= {p.paper_id for p in records}:
            return records
    return arxiv.by_ids(ids)


def ingest(s: Settings, arxiv: ArxivClient | None = None, log=print, allow_missing: bool = False) -> None:
    """Fetch, parse, chunk and index the manifest. Safe to rerun: finished files are kept."""
    from .graph import CitationGraph

    arxiv = arxiv or ArxivClient(s)
    wanted = load_manifest(s)
    live = {p.paper_id: p for p in library_records(s, arxiv, [p.paper_id for p in wanted])}
    papers: list[Paper] = []
    parsed: list[ParsedPaper] = []
    failed: list[str] = []
    for i, want in enumerate(wanted, 1):
        got = live.get(want.paper_id)
        if not got:
            failed.append(f"{want.paper_id}: arXiv returned no record")
            continue
        # A mistyped id would quietly index the wrong paper.
        if SequenceMatcher(None, squash(want.title), squash(got.title)).ratio() < 0.75:
            failed.append(f"{want.paper_id}: expected {want.title!r}, arXiv says {got.title!r}")
            continue
        got.aliases, got.alt_titles = want.aliases, want.alt_titles
        try:
            doc = parse_cached(s, arxiv, got)
        except (ArxivError, ValueError, RuntimeError) as e:
            failed.append(f"{want.paper_id}: {e}")
            if "limiting requests" in str(e):  # asking for the rest would only prolong the block
                raise RuntimeError(f"{len(parsed)} of {len(wanted)} papers are ready. {e}. "
                                   "Finished papers are kept.") from None
            continue
        papers.append(got)
        parsed.append(doc)
        log(f"[{i}/{len(wanted)}] {got.paper_id} {got.title[:60]} "
            f"({len(doc.sections)} sections, {doc.parser})")
    if failed and (not parsed or not allow_missing):
        # Stop before indexing, or a half-filled library would pass for a finished one.
        raise RuntimeError(f"{len(parsed)} of {len(wanted)} papers are ready. Missing:\n" + "\n".join(failed)
                           + "\nRun the same command again. Finished papers are kept.")
    s.data_dir.mkdir(parents=True, exist_ok=True)
    s.metadata_path.write_text(json.dumps([asdict(p) for p in papers], indent=1), encoding="utf-8")
    chunks = [c for doc in parsed for c in chunk_paper(doc, s.chunk_words, s.chunk_overlap)]
    log(f"Embedding {len(chunks)} chunks with {s.embed_backend} ...")
    Index.build(chunks, make_embedder(s), s.index_dir).client.close()
    graph = CitationGraph.build(papers, parsed)
    graph.save(s.graph_path)
    log(f"Done: {len(papers)} papers, {len(chunks)} chunks, {graph.edge_count} citation links.")
    no_refs = [d.paper_id for d in parsed if not d.references]
    if no_refs:
        log(f"WARNING: no reference list found in {', '.join(no_refs)}. Their citations are missing.")
    for line in failed:
        log(f"FAILED {line}")
