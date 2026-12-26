"""Page-preserving text extraction for born-digital PDFs, without layout models."""

import re
import uuid
from pathlib import Path

import pypdfium2
from docling.utils.locks import pypdfium2_lock

from .models import Chunk, PaperMeta, ParsedPaper, Section
from .parsing import ParseError


def extract(path: Path, meta: PaperMeta, limit: int) -> ParsedPaper:
    chunks: list[Chunk] = []
    sections: list[Section] = []
    with pypdfium2_lock, pypdfium2.PdfDocument(path) as pdf:
        pages = len(pdf)
        if pages > limit:
            raise ParseError(f"{path.name} has {pages} pages; the limit is {limit}")
        for number in range(1, pages + 1):
            page = pdf[number - 1]
            try:
                # PDFium marks discretionary line breaks with U+0002.
                text = page.get_textpage().get_text_bounded().replace("\x02", "")
            finally:
                page.close()
            text = re.sub(r"(?<=\w)-\r?\n(?=[a-z])", "", text)
            text = " ".join(text.split())
            if not text:
                continue
            label = f"Page {number}"
            section = Section(name=label, path=label, depth=1, page=number)
            sections.append(section)
            while text:
                end = len(text)
                if end > 1350:
                    end = text.rfind(". ", 650, 1350) + 1 or text.rfind(" ", 650, 1350)
                    if end < 1:
                        end = 1350
                key = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{meta.paper_id}/plain/{len(chunks)}"))
                section.chunk_ids.append(key)
                chunks.append(
                    Chunk(
                        chunk_id=key,
                        paper_id=meta.paper_id,
                        title=meta.title,
                        section=label,
                        page=number,
                        text=text[:end],
                        order=len(chunks),
                    )
                )
                text = text[end:].lstrip()
    if not chunks:
        raise ParseError(f"No embedded text in {path.name}")
    return ParsedPaper(meta=meta, pages=pages, sections=sections, chunks=chunks)
