"""Tests for EPUB and PDF ingestion."""

from pathlib import Path

import pytest

from pagecast.exceptions import UnsupportedFormatError
from pagecast.ingestion import ingest_book


def test_ingest_epub(sample_epub: Path) -> None:
    book = ingest_book(sample_epub)
    assert book.title == "The Starlight Compass"
    assert book.author == "Ada Public"
    assert len(book.chapters) == 2
    assert book.chapters[0].title == "Chapter 1: Departure"
    assert "brass compass" in book.chapters[0].text
    assert book.chapters[1].title == "Chapter 2: Open Water"
    assert book.total_words > 40


def test_ingest_pdf_strips_headers_and_splits_toc(sample_pdf: Path) -> None:
    book = ingest_book(sample_pdf)
    assert book.title == "Notes on Celestial Navigation"
    assert book.author == "Galileo Public"
    assert len(book.chapters) == 2
    assert book.chapters[0].title == "Chapter 1: Measuring the Horizon"
    assert "latitude" in book.chapters[0].text  # de-hyphenated
    # Repeated running header should be stripped from chapters
    assert not book.chapters[1].text.startswith("Notes on Celestial Navigation")
    assert book.cover_bytes is not None


def test_ingest_unsupported_extension(tmp_path: Path) -> None:
    bad = tmp_path / "notes.docx"
    bad.write_text("hello", encoding="utf-8")
    with pytest.raises(UnsupportedFormatError):
        ingest_book(bad)
