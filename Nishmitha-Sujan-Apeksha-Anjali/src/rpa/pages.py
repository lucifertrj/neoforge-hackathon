"""One page of a paper as a picture, with a quote marked on it, so a reader can check a citation in the original."""

import base64
import io
import unicodedata
from pathlib import Path

import pypdfium2
from docling.utils.locks import pypdfium2_lock  # PDFium is not thread-safe, and Docling uses it too
from pydantic import BaseModel

_WIDTH = 1240  # pixels: sharp on a dense screen, and about 150 KB


class PageView(BaseModel):
    page: int  # where the quote is; the page after the one asked for when a paragraph ran over
    pages: int
    width: int
    height: int
    image: str  # data URL
    marks: list[tuple[float, float, float, float]]  # left, top, width, height, as shares of the page


def view(pdf: Path, page: int, quote: str = "") -> PageView:
    with pypdfium2_lock:
        document = pypdfium2.PdfDocument(pdf)
        try:
            if not 1 <= page <= len(document):
                raise ValueError(f"the paper has {len(document)} pages")
            marks: list[tuple[float, float, float, float]] = []
            for n in (page, page + 1):
                if quote and n <= len(document) and (marks := _find(document[n - 1], quote)):
                    page = n
                    break
            sheet = document[page - 1]
            picture = sheet.render(scale=_WIDTH / sheet.get_width()).to_pil().convert("RGB")
            pages = len(document)
        finally:
            document.close()
    buffer = io.BytesIO()
    picture.save(buffer, "WEBP", quality=82, method=4)
    image = "data:image/webp;base64," + base64.b64encode(buffer.getvalue()).decode()
    return PageView(page=page, pages=pages, width=picture.width, height=picture.height, image=image, marks=marks)


def _letters(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", text).lower() if c.isalnum())


def _pieces(page: str, quote: str) -> list[tuple[int, int]]:
    """Where the quote is on the page, as (start, end). In more than one piece when it runs over a column break or
    through a numbered list, where the PDF holds other text in between. Empty unless most of it is found."""
    found: list[tuple[int, int]] = []
    at = after = 0
    while at < len(quote):
        low, high = 0, len(quote) - at  # the longest stretch from here that is on the page
        while low < high:
            middle = (low + high + 1) // 2
            low, high = (middle, high) if quote[at : at + middle] in page else (low, middle - 1)
        if low >= min(8, len(quote)):
            stretch = quote[at : at + low]
            start = page.find(stretch, after)
            start = start if start >= 0 else page.find(stretch)
            found.append((start, start + low))
            after = start + low
            at += low
        else:
            at += 1
    return found if sum(b - a for a, b in found) >= 0.8 * len(quote) else []


def _find(sheet: pypdfium2.PdfPage, quote: str) -> list[tuple[float, float, float, float]]:
    """Boxes around the quote, one for each line. Only letters and digits are compared, because the parser and the
    PDF disagree on spaces, hyphens at line ends and quotation marks."""
    text = sheet.get_textpage()
    letters, places = [], []
    for i in range(text.count_chars()):
        for c in _letters(text.get_text_range(i, 1)):
            letters.append(c)
            places.append(i)
    wanted = _letters(quote)
    pieces = _pieces("".join(letters), wanted) if len(wanted) >= 8 else []
    if not pieces:
        return []
    width, height = sheet.get_size()
    lines: list[list[float]] = []
    for i in dict.fromkeys(places[k] for start, end in pieces for k in range(start, end)):
        left, bottom, right, top = text.get_charbox(i, loose=True)
        same_line = lines and abs(lines[-1][1] - bottom) < (top - bottom) * 0.6 and left > lines[-1][0] - 1
        if same_line and left - lines[-1][2] < 40:
            last = lines[-1]
            last[1], last[2], last[3] = min(last[1], bottom), max(last[2], right), max(last[3], top)
        else:
            lines.append([left, bottom, right, top])
    return [
        (round(x0 / width, 4), round(1 - y1 / height, 4), round((x1 - x0) / width, 4), round((y1 - y0) / height, 4))
        for x0, y0, x1, y1 in lines
    ]
