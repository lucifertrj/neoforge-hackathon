"""Builders and fakes shared by the tests."""

from docling_core.types.doc import (
    BoundingBox,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
    TableCell,
    TableData,
)

from rpa.models import PaperMeta
from rpa.structure import build


def prov(page):
    return ProvenanceItem(page_no=page, bbox=BoundingBox(l=0, t=0, r=1, b=1), charspan=(0, 1))


def document(*items, pages=9):
    """items: ("h", text[, page]) heading, ("p", text[, page]) paragraph, ("t", caption, rows[, page]) table."""
    d = DoclingDocument(name="test")
    for n in range(1, pages + 1):
        d.add_page(page_no=n, size=Size(width=1, height=1))
    for kind, text, *rest in items:
        if kind == "h":
            d.add_heading(text, prov=prov(rest[0] if rest else 1))
        elif kind == "p":
            d.add_text(DocItemLabel.TEXT, text, prov=prov(rest[0] if rest else 1))
        else:
            rows, page = rest[0], rest[1] if len(rest) > 1 else 1
            cells = [
                TableCell(
                    text=v,
                    start_row_offset_idx=r,
                    end_row_offset_idx=r + 1,
                    start_col_offset_idx=c,
                    end_col_offset_idx=c + 1,
                    column_header=r == 0,
                )
                for r, row in enumerate(rows)
                for c, v in enumerate(row)
            ]
            caption = d.add_text(DocItemLabel.CAPTION, text, prov=prov(page))
            d.add_table(
                TableData(num_rows=len(rows), num_cols=len(rows[0]), table_cells=cells),
                caption=caption,
                prov=prov(page),
            )
    return d


def paper(*items, paper_id="2310.08560", title="MemGPT: Towards LLMs as Operating Systems", short="MemGPT"):
    return build(document(*items), PaperMeta(paper_id=paper_id, title=title, short=short))
