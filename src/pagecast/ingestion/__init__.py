"""Document ingestion router for EPUB and PDF books."""

from __future__ import annotations

from pathlib import Path

from pagecast.exceptions import IngestionError, UnsupportedFormatError
from pagecast.ingestion.base import BookParser
from pagecast.ingestion.epub import EpubParser
from pagecast.ingestion.llm_cleaner import (
    MockRewriter,
    OpenAICompatibleRewriter,
    SelectiveLLMCleaner,
    TextRewriter,
)
from pagecast.ingestion.pdf import PdfParser
from pagecast.models import Book

_PARSERS: dict[str, type[BookParser]] = {
    ".epub": EpubParser,
    ".pdf": PdfParser,
}

SUPPORTED_EXTENSIONS = tuple(_PARSERS.keys())


def ingest_book(path: str | Path, *, skip_code: bool = True) -> Book:
    """Parse an EPUB or PDF file into a normalized Book object."""
    book_path = Path(path)
    if not book_path.exists():
        raise IngestionError(f"Input file does not exist: {book_path}")

    ext = book_path.suffix.lower()
    parser_cls = _PARSERS.get(ext)
    if parser_cls is None:
        raise UnsupportedFormatError(
            f"Unsupported file format '{ext}'. Supported formats: {', '.join(SUPPORTED_EXTENSIONS)}"
        )

    return parser_cls().parse(book_path, skip_code=skip_code)


__all__ = [
    "BookParser",
    "EpubParser",
    "MockRewriter",
    "OpenAICompatibleRewriter",
    "PdfParser",
    "SUPPORTED_EXTENSIONS",
    "SelectiveLLMCleaner",
    "TextRewriter",
    "ingest_book",
]
