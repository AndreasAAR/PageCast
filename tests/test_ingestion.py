"""Tests for EPUB and PDF ingestion."""

from pathlib import Path

import pymupdf
import pytest
from ebooklib import epub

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


def test_ingest_epub_skips_pre_code_but_keeps_inline_code(tmp_path: Path) -> None:
    book = epub.EpubBook()
    book.set_identifier("code-test-epub")
    book.set_title("Practical Systems")
    book.set_language("en")
    book.add_author("Dev Author")

    ch = epub.EpubHtml(title="Chapter 1: APIs", file_name="c1.xhtml", lang="en")
    ch.content = (
        "<html><body><h1>Chapter 1: APIs</h1>"
        "<p>Use <code>FastAPI</code> to build clean asynchronous web services for data pipelines.</p>"
        "<pre><code>import fastapi\napp = fastapi.FastAPI()\n@app.get('/')\ndef root(): return {'ok': True}</code></pre>"
        "<p>This architecture keeps endpoints readable, typed, and straightforward to test.</p>"
        "</body></html>"
    )
    book.add_item(ch)
    book.toc = (ch,)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav", ch]

    out = tmp_path / "tech.epub"
    epub.write_epub(str(out), book)

    parsed = ingest_book(out, skip_code=True)
    text = parsed.chapters[0].text
    assert "Use FastAPI to build clean" in text
    assert "Code example omitted." in text
    assert "import fastapi" not in text

    parsed_with_code = ingest_book(out, skip_code=False)
    assert "import fastapi" in parsed_with_code.chapters[0].text


def test_ingest_pdf_skips_monospace_code_blocks(tmp_path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "Databases use indexes to speed up analytical queries across large tables.",
        fontname="helv",
        fontsize=11,
    )
    page.insert_text(
        (72, 110),
        "CREATE INDEX idx_users_email ON users(email);\nSELECT * FROM users WHERE email = 'a@b.com';",
        fontname="cour",
        fontsize=10,
    )
    page.insert_text(
        (72, 160),
        "Indexes trade extra disk space and slightly slower writes for much faster lookups.",
        fontname="helv",
        fontsize=11,
    )
    pdf_path = tmp_path / "tech.pdf"
    doc.save(str(pdf_path))
    doc.close()

    parsed = ingest_book(pdf_path, skip_code=True)
    text = parsed.chapters[0].text
    assert "Databases use indexes" in text
    assert "Code example omitted." in text
    assert "CREATE INDEX" not in text
    assert "Indexes trade extra disk space" in text

    parsed_keep = ingest_book(pdf_path, skip_code=False)
    assert "CREATE INDEX" in parsed_keep.chapters[0].text
