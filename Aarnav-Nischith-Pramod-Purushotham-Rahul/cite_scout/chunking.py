"""Split sections into overlapping chunks on sentence boundaries."""
from __future__ import annotations

import re

from .models import Chunk, ParsedPaper

SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\[(\"'])")


def split_words(text: str, size: int, overlap: int) -> list[str]:
    pieces: list[list[str]] = []
    for sentence in SENTENCE.split(text):
        words = sentence.split()
        # A table can be one endless "sentence", so cut it by length.
        pieces += [words[i:i + size] for i in range(0, len(words), size)]
    chunks: list[str] = []
    current: list[str] = []
    fresh = 0  # words added since the last chunk was written
    for piece in pieces:
        if fresh and len(current) + len(piece) > size:
            chunks.append(" ".join(current))
            current, fresh = current[-overlap:] if overlap else [], 0
        current = current + piece
        fresh += len(piece)
    if fresh:
        chunks.append(" ".join(current))
    return chunks


def chunk_paper(paper: ParsedPaper, size: int, overlap: int) -> list[Chunk]:
    out: list[Chunk] = []
    for section in paper.sections:
        for text in split_words(section.text, size, overlap):
            if len(text.split()) >= 8:  # page numbers and stray labels
                out.append(Chunk(f"{paper.paper_id}:{len(out)}", paper.paper_id, paper.title,
                                 paper.year, section.title, text))
    return out
