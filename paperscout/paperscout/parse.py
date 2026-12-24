"""Step 1: parse the PDFs and cut them into chunks that know their paper and section.

    python -m paperscout.parse --parser docling  # the case study's choice (slow on CPU, downloads models once)
    python -m paperscout.parse --parser pymupdf  # fast fallback, no models

Writes data/parsed/<paper_id>.<parser>.md (one per paper, to check by eye) and data/chunks.<parser>.jsonl.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import time
from pathlib import Path

from .config import DATA_DIR, PARSED_DIR, PDF_DIR, PARSER

# Sections that only add noise to retrieval.
SKIP_SECTIONS = re.compile(r"^(\d+\.?\s*)?(references|bibliography|acknowledg)", re.I)
CHUNK_WORDS = 300
OVERLAP_WORDS = 50


# ---------- PDF -> Markdown ----------

def parse_docling(pdf: Path) -> str:
    from docling.document_converter import DocumentConverter

    global _converter
    try:
        _converter
    except NameError:
        _converter = DocumentConverter()
    return _converter.convert(str(pdf)).document.export_to_markdown()


NUMBERED_RE = re.compile(r"^(\d{1,2}(\.\d{1,2}){0,2}\.?|[A-H](\.\d{1,2}){0,2}\.?)\s+[A-Z][A-Za-z0-9 ,:&()'\-/]{2,75}$")
STANDARD_RE = re.compile(r"^(abstract|introduction|related work|background|method(s|ology)?|approach|experiments?|"
                         r"evaluation|results|discussion|limitations|conclusions?|future work|references|"
                         r"acknowledge?ments?|appendix)\b", re.I)


def parse_pymupdf(pdf: Path) -> str:
    """Rough fallback, no layout model. A line is a heading if it is short, bold or larger than
    the body text, and is either numbered ("3.2 Memory Retrieval") or a standard section name."""
    import fitz

    doc = fitz.open(pdf)
    lines = []  # (text, size, bold)
    for page in doc:
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                spans = [s for s in line["spans"] if s["text"].strip()]
                if spans:
                    lines.append((" ".join(s["text"].strip() for s in spans), max(s["size"] for s in spans),
                                  all("bold" in s["font"].lower() or s["flags"] & 16 for s in spans)))
    body = statistics.median(s for _, s, _ in lines) if lines else 10
    out, i = [], 0
    while i < len(lines):
        text, size, bold = lines[i]
        # Some PDFs put the section number and the title on separate lines: "3" then "Method".
        if re.fullmatch(r"\d+(\.\d+)*\.?", text) and i + 1 < len(lines):
            text, size, bold = f"{text} {lines[i + 1][0]}", max(size, lines[i + 1][1]), bold and lines[i + 1][2]
            joined = True
        else:
            joined = False
        emphasised = size > body + 0.5 or bold
        numbered = NUMBERED_RE.match(text) and not text.endswith((".", ",", "-", ":"))
        standard = text[:1].isupper() and STANDARD_RE.match(text) and len(text.split()) <= 4
        if emphasised and len(text) < 80 and (numbered or standard):
            out.append(f"\n## {text}\n")
            i += 2 if joined else 1
            continue
        out.append(lines[i][0])
        i += 1
    return "\n".join(out)


# ---------- Markdown -> chunks ----------

def split_sections(md: str) -> list[tuple[str, str]]:
    sections, name, buf = [], "Front matter", []
    for line in md.splitlines():
        m = re.match(r"^#{1,6}\s+(.*)", line)
        if m:
            if buf:
                sections.append((name, "\n".join(buf)))
            name, buf = m.group(1).strip(), []
        else:
            buf.append(line)
    if buf:
        sections.append((name, "\n".join(buf)))
    return sections


def chunk_words(text: str) -> list[str]:
    words = text.split()
    if not words:
        return []
    step = CHUNK_WORDS - OVERLAP_WORDS
    return [" ".join(words[i : i + CHUNK_WORDS]) for i in range(0, max(len(words) - OVERLAP_WORDS, 1), step)]


def make_chunks(paper: dict, md: str) -> list[dict]:
    chunks = []
    for section, text in split_sections(md):
        if SKIP_SECTIONS.match(section):
            continue
        for i, piece in enumerate(chunk_words(text)):
            if len(piece.split()) < 25:  # page furniture, captions on their own
                continue
            chunks.append(
                {
                    "chunk_id": f"{paper['paper_id']}::{section[:60]}::{i}",
                    "paper_id": paper["paper_id"],
                    "title": paper["title"],
                    "section": section,
                    "url": paper["url"],
                    "text": piece,
                }
            )
    return chunks


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--parser", choices=["docling", "pymupdf"], default=PARSER)
    args = ap.parse_args()
    parse = parse_docling if args.parser == "docling" else parse_pymupdf

    papers = json.loads((DATA_DIR / "papers.json").read_text(encoding="utf-8"))
    PARSED_DIR.mkdir(parents=True, exist_ok=True)
    all_chunks, t0 = [], time.time()
    for p in papers:
        md_file = PARSED_DIR / f"{p['paper_id']}.{args.parser}.md"
        if not md_file.exists():
            t = time.time()
            md_file.write_text(parse(PDF_DIR / f"{p['paper_id']}.pdf"), encoding="utf-8")
            print(f"  parsed {p['paper_id']} in {time.time() - t:.1f}s")
        chunks = make_chunks(p, md_file.read_text(encoding="utf-8"))
        all_chunks.extend(chunks)
    chunks_file = DATA_DIR / f"chunks.{args.parser}.jsonl"
    with chunks_file.open("w", encoding="utf-8") as f:
        for c in all_chunks:
            f.write(json.dumps(c) + "\n")
    n_sections = len({(c["paper_id"], c["section"]) for c in all_chunks})
    print(f"{len(papers)} papers -> {n_sections} sections -> {len(all_chunks)} chunks "
          f"({args.parser}, {time.time() - t0:.0f}s) -> {chunks_file}")


if __name__ == "__main__":
    main()
