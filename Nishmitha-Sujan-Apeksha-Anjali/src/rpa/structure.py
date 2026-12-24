"""Docling document → section tree and chunks.

Docling finds headings but gives every PDF heading the same level, and now and then takes a figure label
for a heading. The hierarchy is rebuilt here from the numbering authors put in their headings. A heading
that does not fit the numbering becomes a child of the section it appears in, so reading that section
still returns everything in it.
"""

import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .models import Chunk, PaperMeta, ParsedPaper, Section

if TYPE_CHECKING:
    from docling_core.types.doc import DoclingDocument

STRUCTURE_VERSION = 1  # bump when a change here should rebuild stored papers and the index

MAX_CHARS = 1600  # about 400 tokens, under the embedding model's 512
MAX_TABLE_CHARS = 4000
FRONT_MATTER = "Front matter"

_NUMBERED = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,4})\.?\s+(?=\S)(.+)$")
_LETTERED = re.compile(r"^(?:Appendix\s+)?([A-Z](?:\.\d{1,2}){1,4}|(?<=Appendix )[A-Z]|[A-Z](?=[.:]?\s))[.:]?\s+(.+)$")
_ROMAN = re.compile(r"^([IVX]{1,5})\.\s+(.+)$")
_TOP_LEVEL = re.compile(
    r"^(abstract|introduction|related work|conclusions?|discussion|limitations?|references|bibliography|"
    r"acknowledge?ments?|appendix|appendices|supplementary materials?|ethics statement|impact statement|"
    r"broader impacts?|reproducibility statement|author contributions?|contents|table of contents|"
    r"neurips paper checklist)\b[\s:.]*",
    re.I,
)
_REFERENCES = re.compile(r"^(references|bibliography)\b", re.I)
_UNSEARCHABLE = re.compile(r"^(references|bibliography|contents|table of contents|neurips paper checklist)\b", re.I)
_ROMAN_VALUES = {r: i for i, r in enumerate("I II III IV V VI VII VIII IX X XI XII XIII XIV XV".split(), 1)}


@dataclass
class _Heading:
    number: str
    name: str
    depth: int


class _Outline:
    """Turns a stream of heading texts into (number, name, depth), using the paper's own numbering."""

    def __init__(self, headings: list[str]):
        self.numbered = sum(bool(_NUMBERED.match(h) or _ROMAN.match(h)) for h in headings) >= 3
        self.top = 0
        self.letter = ""
        self.depth = 0  # depth of the last heading that had a place in the hierarchy
        self.past_references = False
        self.in_appendix = False  # a numbered or lettered heading has appeared after the references

    def place(self, text: str) -> _Heading:
        if not self.numbered:
            self.past_references |= bool(_REFERENCES.match(text))
            return _Heading("", text, 1)
        if (m := _NUMBERED.match(text)) and self._follows(int(m[1].split(".")[0])):
            self.top = int(m[1].split(".")[0])
            self.depth = m[1].count(".") + 1
            self.in_appendix = self.past_references
            return _Heading(m[1], m[2], self.depth)
        if (m := _ROMAN.match(text)) and self._follows(_ROMAN_VALUES.get(m[1], 0)):
            self.top, self.depth = _ROMAN_VALUES[m[1]], 1
            return _Heading(m[1], m[2], 1)
        if (m := _LETTERED.match(text)) and self._letter_follows(m[1]):
            self.letter, self.depth = m[1][0], m[1].count(".") + 1
            self.in_appendix = True
            return _Heading(m[1], m[2], self.depth)
        if _TOP_LEVEL.match(text) or (self.past_references and not self.in_appendix):
            self.past_references |= bool(_REFERENCES.match(text))
            self.depth = 1
            return _Heading("", text, 1)
        return _Heading("", text, self.depth + 1)

    def _follows(self, top: int) -> bool:
        """Rejects list items such as "1. Do this" that Docling took for a heading in the middle of §4."""
        return top > 0 and (self.top <= top <= self.top + 2)

    def _letter_follows(self, number: str) -> bool:
        if "." not in number and not (self.past_references or self.letter):
            return False  # "A Survey of ..." is a title, not Appendix A
        return not self.letter or 0 <= ord(number[0]) - ord(self.letter) <= 2


@dataclass
class _Block:
    text: str
    page: int
    kind: str  # heading, text, table


def build(document: "DoclingDocument", meta: PaperMeta) -> ParsedPaper:
    blocks = list(_blocks(document))
    title_key = _key(meta.title)
    headings = [b.text for b in blocks if b.kind == "heading"]
    outline = _Outline(headings)

    sections = [Section(name=FRONT_MATTER, path=FRONT_MATTER, depth=1, page=1)]
    bodies: list[list[_Block]] = [[]]
    ancestors: list[Section] = []
    for block in blocks:
        if block.kind != "heading":
            bodies[-1].append(block)
            continue
        if len(sections) == 1 and block.page == 1 and _same_title(_key(block.text), title_key):
            continue  # the paper's own title
        h = outline.place(block.text)
        ancestors = [a for a in ancestors if a.depth < h.depth]
        label = f"{h.number} {h.name}".strip()
        path = " > ".join([*(f"{a.number} {a.name}".strip() for a in ancestors), label])
        section = Section(number=h.number, name=h.name, path=path, depth=h.depth, page=block.page)
        sections.append(section)
        bodies.append([])
        ancestors.append(section)

    has_abstract = any(re.match(r"abstract", s.name, re.I) for s in sections)
    chunks: list[Chunk] = []
    for section, body in zip(sections, bodies, strict=True):
        root = section.path.split(" > ")[0]
        searchable = not _UNSEARCHABLE.match(root) and not (root == FRONT_MATTER and has_abstract)
        for text, page, kind in _pack(body):
            order = len(chunks)
            chunk_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{meta.paper_id}/{STRUCTURE_VERSION}/{order}"))
            section.chunk_ids.append(chunk_id)
            chunks.append(
                Chunk(
                    chunk_id=chunk_id,
                    paper_id=meta.paper_id,
                    title=meta.title,
                    section=section.path,
                    page=page,
                    kind="table" if kind == "table" else "text",
                    text=text,
                    order=order,
                    searchable=searchable,
                )
            )
    return ParsedPaper(meta=meta, pages=len(document.pages), sections=sections, chunks=chunks)


def _blocks(document: "DoclingDocument") -> Iterator[_Block]:
    from docling_core.types.doc import DocItemLabel, TableItem, TextItem

    table_captions = {c.cref for t in document.tables for c in t.captions}
    for item, _ in document.iterate_items():
        prov = getattr(item, "prov", None)
        page = prov[0].page_no if prov else 1
        if isinstance(item, TableItem):
            caption = item.caption_text(document).strip()
            body = _markdown_table(item, document)
            text = "\n".join(p for p in (caption, body) if p)
            if text:
                yield _Block(text, page, "table")
        elif isinstance(item, TextItem) and item.self_ref not in table_captions:
            text = (item.text or item.orig or "").strip()
            if not text:
                continue
            is_heading = item.label in (DocItemLabel.SECTION_HEADER, DocItemLabel.TITLE) and len(text) <= 200
            yield _Block(" ".join(text.split()) if is_heading else text, page, "heading" if is_heading else "text")


def _markdown_table(item: "object", document: "DoclingDocument") -> str:
    frame = item.export_to_dataframe(doc=document)  # type: ignore[attr-defined]
    if frame.empty:
        return ""

    def cell(value: object) -> str:
        return " ".join(str(value).split()).replace("|", "\\|")

    header = [cell(c) for c in frame.columns]
    rows = [[cell(v) for v in row] for row in frame.itertuples(index=False)]
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(r) + " |" for r in lines)


def _pack(body: list[_Block]) -> Iterator[tuple[str, int, str]]:
    """Joins paragraphs up to MAX_CHARS. A chunk never mixes paragraphs from two pages.

    A paragraph that runs over a page break is cited to the page it starts on.
    """
    held: list[str] = []
    page = 0
    for block in body:
        if held and (block.kind == "table" or block.page != page or sum(map(len, held)) + len(block.text) > MAX_CHARS):
            yield "\n\n".join(held), page, "text"
            held = []
        if block.kind == "table":
            for part in _split_table(block.text):
                yield part, block.page, "table"
            continue
        page = block.page
        *full, last = _split_text(block.text)
        for part in full:
            yield part, page, "text"
        held.append(last)
    if held:
        yield "\n\n".join(held), page, "text"


def _split_text(text: str) -> list[str]:
    if len(text) <= MAX_CHARS:
        return [text]
    parts, current = [], ""
    for sentence in re.split(r"(?<=[.!?;])\s+", text):
        while len(sentence) > MAX_CHARS:  # code or a formula with no sentence breaks
            cut = sentence.rfind(" ", 0, MAX_CHARS)
            cut = cut if cut > 0 else MAX_CHARS
            if current:
                parts.append(current)
                current = ""
            parts.append(sentence[:cut])
            sentence = sentence[cut:].lstrip()
        if current and len(current) + len(sentence) >= MAX_CHARS:
            parts.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    return [*parts, current] if current else parts


def _split_table(text: str) -> list[str]:
    """Splits a long table by rows and repeats the caption and header on each part."""
    if len(text) <= MAX_TABLE_CHARS:
        return [text]
    lines = text.split("\n")
    rule = next((i for i, line in enumerate(lines) if line.startswith("| --- ")), 0)
    head, rows = lines[: rule + 1], lines[rule + 1 :]
    parts, current = [], list(head)
    for row in rows:
        if len(current) > len(head) and sum(map(len, current)) + len(row) > MAX_TABLE_CHARS:
            parts.append("\n".join(current))
            current = list(head)
        current.append(row)
    return [*parts, "\n".join(current)]


def _key(text: str) -> str:
    return re.sub(r"\W+", "", text).lower()


def _same_title(a: str, b: str) -> bool:
    return bool(a) and bool(b) and (a in b or b in a)
