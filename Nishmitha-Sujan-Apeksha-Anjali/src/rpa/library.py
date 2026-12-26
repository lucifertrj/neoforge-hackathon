"""Papers on disk: download, parse once, look up sections."""

import re
import uuid
from difflib import SequenceMatcher
from pathlib import Path

import yaml

from .arxiv import ArxivClient
from .models import Chunk, PaperMeta, ParsedPaper, Section
from .parsing import DoclingParser
from .structure import FRONT_MATTER, STRUCTURE_VERSION, build


def load_manifest(path: Path) -> list[PaperMeta]:
    entries = yaml.safe_load(path.read_text(encoding="utf-8"))["papers"]
    return [
        PaperMeta(paper_id=e["id"], title=e["title"], short=e.get("short", ""), published=str(e.get("year", "")))
        for e in entries
    ]


class Library:
    """Keeps, for each paper, the PDF, Docling's full output, and the structure built from it.

    Docling's output is kept because parsing is the slow part: a change to the chunker then costs seconds.
    """

    def __init__(self, root: Path, arxiv: ArxivClient, parser: DoclingParser, *, plain: bool = False):
        self.plain = plain
        self.root, self.arxiv, self.parser = root, arxiv, parser
        self._memory: dict[str, ParsedPaper] = {}

    def pdf_path(self, paper_id: str) -> Path:
        return self.root / "pdf" / f"{_file(paper_id)}.pdf"

    def docling_path(self, paper_id: str) -> Path:
        return self.root / "docling" / f"{_file(paper_id)}.json"

    def parsed(self, meta: PaperMeta) -> bool:
        if self.plain:
            return self._stored(meta).exists()
        return self.docling_path(meta.paper_id).exists()

    def _stored(self, meta: PaperMeta) -> Path:
        version = "plain-v2" if self.plain else f"v{STRUCTURE_VERSION}"
        return self.root / "parsed" / version / f"{_file(meta.paper_id)}.json"

    def get(self, meta: PaperMeta) -> ParsedPaper:
        """The structured paper, downloading and parsing it if this is the first time."""
        if meta.paper_id in self._memory:
            return self._memory[meta.paper_id]
        stored = self._stored(meta)
        if stored.exists():
            paper = ParsedPaper.model_validate_json(stored.read_text(encoding="utf-8"))
        else:
            if self.plain:
                from .plain_pdf import extract

                pdf = self.arxiv.download_pdf(meta.paper_id, self.root / "pdf")
                paper = extract(pdf, meta, self.parser.max_pages)
            else:
                paper = build(self._document(meta.paper_id), meta)
            stored.parent.mkdir(parents=True, exist_ok=True)
            _write(stored, paper.model_dump_json())
        self._memory[meta.paper_id] = paper
        return paper

    def forget(self, paper_id: str) -> None:
        """Removes everything kept for a paper, so the next use downloads and parses it again."""
        name = f"{_file(paper_id)}.json"
        self._memory.pop(paper_id, None)
        for path in [self.pdf_path(paper_id), self.docling_path(paper_id), *self.root.glob(f"parsed/*/{name}")]:
            path.unlink(missing_ok=True)

    def _document(self, paper_id: str):
        from docling_core.types.doc import DoclingDocument

        path = self.docling_path(paper_id)
        if path.exists():
            return DoclingDocument.load_from_json(path)
        document = self.parser.parse(self.arxiv.download_pdf(paper_id, self.root / "pdf"))
        path.parent.mkdir(parents=True, exist_ok=True)
        _write(path, document.model_dump_json(by_alias=True, exclude_none=True))
        return document


def _file(paper_id: str) -> str:
    return paper_id.replace("/", "_")


def _write(path: Path, text: str) -> None:
    tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


# -- finding a section by the name a reader would use ------------------------------------------------------

_SYNONYMS = [
    {"method", "methods", "methodology", "approach", "framework", "architecture"},
    {"experiment", "experiments", "evaluation", "evaluations", "results", "experimental"},
    {"conclusion", "conclusions", "discussion"},
    {"limitation", "limitations", "discussion"},
    {"background", "related", "preliminaries"},
]


def outline(paper: ParsedPaper, max_depth: int = 2) -> list[str]:
    return [f"{s.number} {s.name}".strip() for s in paper.sections if s.depth <= max_depth and s.name != FRONT_MATTER]


def find_section(paper: ParsedPaper, wanted: str) -> Section | None:
    """Best match for a section number, name, path, or common synonym; None when nothing is close."""
    want = _norm(wanted.split(" > ")[-1])
    if not want or not paper.sections:
        return None
    if exact := next((s for s in paper.sections if _norm(s.path) == _norm(wanted)), None):
        return exact
    number = re.match(
        r"^(?:section|appendix|§)?\s*([0-9]+(?:\.[0-9]+)*|[A-Za-z](?:\.[0-9]+)*)\.?(?=\s|$)",
        wanted.split(" > ")[-1].strip(),
        re.I,
    )
    if number and (hit := next((s for s in paper.sections if s.number and s.number == number[1].upper()), None)):
        return hit
    scored = [(_score(want, _norm(s.name)), -s.depth, -i, s) for i, s in enumerate(paper.sections)]
    best = max(scored, key=lambda t: t[:3])
    return best[3] if best[0] >= 0.6 else None


def section_chunks(paper: ParsedPaper, section: Section) -> list[Chunk]:
    """The section's own text and that of everything nested in it, in reading order."""
    inside = [s for s in paper.sections if s.path == section.path or s.path.startswith(section.path + " > ")]
    ids = {i for s in inside for i in s.chunk_ids}
    return [c for c in paper.chunks if c.chunk_id in ids]


def _score(want: str, name: str) -> float:
    if want == name:
        return 1.0
    a, b = set(want.split()), set(name.split())
    if a and a <= b:
        return 0.9
    if b and b <= a:
        return 0.8
    for group in _SYNONYMS:
        if a & group and b & group:
            return 0.7
    return SequenceMatcher(None, want, name).ratio() * 0.75  # typos score at most 0.75


def _norm(text: str) -> str:
    text = re.sub(r"^\s*(?:section|appendix)\s+", "", text.lower())
    text = re.sub(r"^\s*(?:\d+(?:\.\d+)*|[a-z]\.\d+(?:\.\d+)*)\.?\s+", "", text)
    return " ".join(re.findall(r"[a-z0-9]+", text))
