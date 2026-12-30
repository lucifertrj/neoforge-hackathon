"""PDF → Docling document. Slow (about 3 s a page on CPU), so callers keep the result on disk."""

import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pypdfium2

if TYPE_CHECKING:
    from docling_core.types.doc import DoclingDocument


class ParseError(RuntimeError):
    pass


class DoclingParser:
    def __init__(self, artifacts: Path | None = None, max_pages: int = 60, threads: int = 4):
        self.artifacts, self.max_pages, self.threads = artifacts, max_pages, threads
        self._converter: Any = None
        self._lock = threading.Lock()  # the converter holds large models; one parse at a time

    def parse(self, pdf: Path) -> "DoclingDocument":
        pages = count_pages(pdf)
        if pages > self.max_pages:
            raise ParseError(f"{pdf.name} has {pages} pages; the limit is {self.max_pages}")
        with self._lock:
            result = self._get_converter().convert(pdf, raises_on_error=False)
        if result.status.value not in ("success", "partial_success") or not result.document.pages:
            raise ParseError(f"Docling could not read {pdf.name}: {result.status.value}")
        return result.document

    def _get_converter(self) -> Any:
        if self._converter is None:
            from docling.datamodel.accelerator_options import AcceleratorOptions
            from docling.datamodel.base_models import InputFormat
            from docling.datamodel.pipeline_options import PdfPipelineOptions
            from docling.document_converter import DocumentConverter, PdfFormatOption

            options = PdfPipelineOptions(
                artifacts_path=str(self.artifacts) if self.artifacts else None,
                do_ocr=False,  # arXiv PDFs carry their own text
                do_table_structure=True,
                accelerator_options=AcceleratorOptions(num_threads=self.threads),
            )
            self._converter = DocumentConverter(
                allowed_formats=[InputFormat.PDF],
                format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
            )
        return self._converter


def count_pages(pdf: Path) -> int:
    try:
        document = pypdfium2.PdfDocument(pdf)
    except pypdfium2.PdfiumError as e:
        raise ParseError(f"{pdf.name} is not a readable PDF") from e
    try:
        return len(document)
    finally:
        document.close()
