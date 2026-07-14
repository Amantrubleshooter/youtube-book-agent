"""PDF text extraction via pypdf."""

from __future__ import annotations

import logging
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from youtube_book_agent.domain.value_objects import SourceDocument

logger = logging.getLogger(__name__)


class PdfExtractionError(Exception):
    """Raised when a PDF cannot be read or yields no usable text."""


class EmptyPdfError(PdfExtractionError):
    """Raised when the PDF opens but contains no extractable text."""


class PypdfExtractor:
    """Extract plain text from a PDF file using pypdf.

    Suitable for text-based PDFs. Scanned/image-only PDFs will raise
    ``EmptyPdfError`` (OCR is out of scope for v1).
    """

    def extract(self, pdf_path: Path) -> SourceDocument:
        path = Path(pdf_path)
        if not path.is_file():
            raise PdfExtractionError(f"PDF not found: {path}")
        if path.suffix.lower() != ".pdf":
            raise PdfExtractionError(f"Expected a .pdf file, got: {path.suffix!r}")

        try:
            reader = PdfReader(str(path))
        except PdfReadError as exc:
            raise PdfExtractionError(f"Failed to open PDF: {path}") from exc
        except OSError as exc:
            raise PdfExtractionError(f"Failed to read PDF: {path}") from exc

        if getattr(reader, "is_encrypted", False):
            try:
                result = reader.decrypt("")
            except Exception as exc:  # noqa: BLE001 - pypdf raises varied types
                raise PdfExtractionError(f"Encrypted PDF cannot be opened: {path}") from exc
            # pypdf returns PasswordType enum or int; falsy / USER_PASSWORD failure => locked
            if int(result) == 0:
                raise PdfExtractionError(f"Encrypted PDF cannot be opened: {path}")

        pages_text: list[str] = []
        for index, page in enumerate(reader.pages):
            try:
                text = page.extract_text() or ""
            except Exception as exc:  # noqa: BLE001 - page extraction can fail per-page
                logger.warning("Failed to extract text from page %s of %s: %s", index + 1, path, exc)
                text = ""
            pages_text.append(text)

        combined = "\n\n".join(pages_text).strip()
        if not combined:
            raise EmptyPdfError(
                f"No extractable text in PDF (scanned/image-only PDFs are not supported): {path}"
            )

        title = _resolve_title(reader, path)
        page_count = len(reader.pages)
        logger.info(
            "Extracted PDF text",
            extra={"stage": "extract_pdf", "job_id": "-"},
        )
        logger.debug("PDF %s: %s pages, %s characters", path.name, page_count, len(combined))

        return SourceDocument(
            title=title,
            text=combined,
            origin="pdf",
            page_count=page_count,
        )


def _resolve_title(reader: PdfReader, path: Path) -> str:
    meta = reader.metadata
    if meta is not None:
        title = getattr(meta, "title", None)
        if isinstance(title, str) and title.strip():
            return title.strip()
    return path.stem
