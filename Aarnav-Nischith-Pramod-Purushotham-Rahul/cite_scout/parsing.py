"""PDF to sections. Docling when available, PyMuPDF as the fast fallback."""
from __future__ import annotations

import importlib.util
import re
from collections import Counter
from pathlib import Path

from .models import Paper, ParsedPaper, Section

NUMBERED = re.compile(r"^(\d{1,2}(\.\d{1,2}){0,3}|[A-Z](\.\d{1,2}){0,3})\.?\s+[A-Z][^.]{2,90}$")
KNOWN = {"abstract", "introduction", "background", "related work", "method", "methods", "approach",
         "experiments", "results", "discussion", "limitations", "conclusion", "conclusions",
         "references", "bibliography", "acknowledgments", "acknowledgements", "acknowledgment",
         "appendix", "evaluation", "ethics statement", "broader impact"}
REFERENCES = re.compile(r"^(\d+\.?\s+)?(references|bibliography)$", re.I)


def parse_pdf(path: Path, paper: Paper, parser: str = "auto") -> ParsedPaper:
    if parser == "auto":
        parser = "docling" if importlib.util.find_spec("docling") else "pymupdf"
    blocks = {"docling": _docling_lines, "pymupdf": _pymupdf_lines}[parser](path)
    sections, references = _assemble(blocks)
    if not sections:
        raise ValueError(f"{paper.paper_id}: no text found in the PDF")
    return ParsedPaper(paper.paper_id, paper.title, paper.year, parser, sections, references)


def _assemble(lines: list[tuple[bool, str]]) -> tuple[list[Section], str]:
    """Group (is_heading, text) pairs into sections and split off the references."""
    sections: list[Section] = []
    references: list[str] = []
    title, body, in_refs = "Front matter", [], False

    def flush() -> None:
        text = _join(body)
        if not text:
            return
        if in_refs:
            references.append(text)
        else:
            sections.append(Section(title, text))

    for is_heading, text in lines:
        if is_heading:
            flush()
            title, body, in_refs = text, [], bool(REFERENCES.match(text))
        else:
            body.append(text)
    flush()
    return sections, "\n".join(references)


def _join(lines: list[str]) -> str:
    """Join lines and undo end-of-line hyphenation."""
    text = re.sub(r"([a-z])-\n([a-z])", r"\1\2", "\n".join(lines))
    return re.sub(r"\s+", " ", text).strip()


def _pymupdf_lines(path: Path) -> list[tuple[bool, str]]:
    import pymupdf

    rows: list[tuple[str, float, bool]] = []  # text, font size, bold
    sizes: Counter[float] = Counter()
    with pymupdf.open(path) as doc:
        for page in doc:
            for block in page.get_text("dict")["blocks"]:
                last_y = None
                for line in block.get("lines", []):
                    if abs(line["dir"][1]) > 0.1:  # the sideways arXiv stamp
                        continue
                    spans = [s for s in line["spans"] if s["text"].strip()]
                    if not spans:
                        continue
                    text = " ".join("".join(s["text"] for s in line["spans"]).split())
                    size = max(s["size"] for s in spans)
                    bold = all(_is_bold(s) for s in spans)
                    for s in spans:
                        sizes[round(s["size"], 1)] += len(s["text"])
                    y = line["bbox"][1]
                    # "3.1" and "Setup" are often separate pieces of one printed line
                    if rows and last_y is not None and abs(y - last_y) < 2:
                        old = rows.pop()
                        rows.append((f"{old[0]} {text}", max(old[1], size), old[2] and bold))
                    else:
                        rows.append((text, size, bold))
                    last_y = y
    if not sizes:
        return []
    body = sizes.most_common(1)[0][0]
    return [(_is_heading(t, size, bold, body), t) for t, size, bold in rows]


def _is_bold(span: dict) -> bool:
    return bool(span["flags"] & 16) or bool(re.search(r"bold|medi|cmbx|-b$", span["font"], re.I))


def _is_heading(text: str, size: float, bold: bool, body: float) -> bool:
    if len(text) > 100:
        return False
    stands_out = bold or size > body + 0.5
    if text.lower().rstrip(".:") in KNOWN or REFERENCES.match(text):
        return stands_out or text.isupper()
    return bool(NUMBERED.match(text)) and stands_out


def _docling_lines(path: Path) -> list[tuple[bool, str]]:
    from docling.document_converter import DocumentConverter

    lines = []
    for raw in DocumentConverter().convert(path).document.export_to_markdown().splitlines():
        text = raw.strip()
        if text and not text.startswith("<!--"):
            heading = text.startswith("#")
            lines.append((heading, text.lstrip("# ").strip() if heading else text))
    return lines
