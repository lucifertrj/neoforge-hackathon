"""A page for checking the parser by eye: each PDF page beside what was extracted from it."""

import base64
import html
import io
import re
from pathlib import Path

import pypdfium2

from .models import Chunk, ParsedPaper

_CSS = """body{font:15px/1.5 system-ui;margin:0;color:#1c2430;background:#f4f5f7}
h1{font-size:20px;margin:20px}.page{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:20px;margin:20px;padding:16px;
background:#fff;border:1px solid #d9dde3}.page img{width:100%}.chunk{border-left:3px solid #2f6f6b;margin:0 0 14px;
padding:2px 12px;white-space:pre-wrap;overflow-x:auto}.table{border-color:#b4600a}.meta{font-size:12px;color:#5a6575}
table{border-collapse:collapse;font-size:12px;white-space:normal}td,th{border:1px solid #d9dde3;padding:3px 6px}"""


def write_page(paper: ParsedPaper, pdf: Path, out: Path, scale: float = 1.4) -> Path:
    document = pypdfium2.PdfDocument(pdf)
    parts = [
        f"<!doctype html><meta charset=utf-8><title>{html.escape(paper.meta.label)}</title><style>{_CSS}</style>"
        f"<h1>{html.escape(paper.meta.label)}: {paper.pages} pages, {len(paper.chunks)} chunks</h1>"
    ]
    for n in range(len(document)):
        buffer = io.BytesIO()
        document[n].render(scale=scale).to_pil().convert("RGB").save(buffer, "JPEG", quality=75)
        image = base64.b64encode(buffer.getvalue()).decode()
        chunks = "".join(_chunk(c) for c in paper.chunks if c.page == n + 1)
        parts.append(
            f'<section class=page><img alt="Page {n + 1} of the PDF" src="data:image/jpeg;base64,{image}">'
            f"<div>{chunks or '<p>Nothing was extracted from this page.</p>'}</div></section>"
        )
    document.close()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(parts), encoding="utf-8")
    return out


def _chunk(c: Chunk) -> str:
    body = html.escape(c.text)
    if c.kind == "table":
        lines = c.text.split("\n")
        rows = [line for line in lines if line.startswith("|") and not line.startswith("| ---")]
        caption = "\n".join(line for line in lines if not line.startswith("|"))
        cells = "".join(
            "<tr>" + "".join(f"<td>{html.escape(v.strip())}</td>" for v in re.split(r"(?<!\\)\|", r)[1:-1]) + "</tr>"
            for r in rows
        )
        body = f"{html.escape(caption)}<table>{cells}</table>"
    hidden = "" if c.searchable else " (not searchable)"
    return f'<div class="chunk {c.kind}"><div class=meta>{html.escape(c.section)}{hidden}</div>{body}</div>'
