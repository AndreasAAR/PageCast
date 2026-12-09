"""EPUB parser using EbookLib and BeautifulSoup."""

from __future__ import annotations

import warnings
from pathlib import Path

import ebooklib
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
from ebooklib import epub

from pagecast.exceptions import IngestionError
from pagecast.ingestion.cleaner import CODE_OMITTED_CUE, clean_text
from pagecast.models import Book, Chapter

# Skip boilerplate front/back matter sections that make poor audio chapters
_SKIP_TITLE_KEYWORDS = frozenset(
    {
        "table of contents",
        "contents",
        "copyright",
        "title page",
        "cover",
        "colophon",
        "also by",
    }
)


def _extract_cover(book: epub.EpubBook) -> tuple[bytes | None, str]:
    """Attempt to extract cover image bytes and extension from an EPUB."""
    for item in book.get_items_of_type(ebooklib.ITEM_COVER):
        ext = Path(item.get_name()).suffix.lower() or ".jpg"
        return item.get_content(), ext

    for item in book.get_items_of_type(ebooklib.ITEM_IMAGE):
        name = item.get_name().lower()
        if "cover" in name:
            ext = Path(name).suffix.lower() or ".jpg"
            return item.get_content(), ext

    return None, ".jpg"


def _extract_title_from_soup(soup: BeautifulSoup, fallback: str) -> str:
    for tag in ("h1", "h2", "h3", "title"):
        el = soup.find(tag)
        if el:
            text = el.get_text(" ", strip=True)
            if text and len(text) <= 140:
                return text
    return fallback


class EpubParser:
    """Parses EPUB 2/3 files in spine order into normalized chapters."""

    min_chapter_words: int = 15

    def parse(self, path: Path, *, skip_code: bool = True) -> Book:
        try:
            raw_book = epub.read_epub(str(path), options={"ignore_ncx": True})
        except Exception as exc:
            raise IngestionError(f"Failed to read EPUB '{path}': {exc}") from exc

        title_meta = raw_book.get_metadata("DC", "title")
        title = title_meta[0][0].strip() if title_meta else path.stem

        author_meta = raw_book.get_metadata("DC", "creator")
        author = author_meta[0][0].strip() if author_meta else "Unknown Author"

        lang_meta = raw_book.get_metadata("DC", "language")
        language = lang_meta[0][0].strip() if lang_meta else "en"

        cover_bytes, cover_ext = _extract_cover(raw_book)

        # Follow spine order so chapters match reading order
        items_by_id = {item.get_id(): item for item in raw_book.get_items()}
        ordered_items = []
        for spine_id, _linear in raw_book.spine:
            item = items_by_id.get(spine_id)
            if item is not None and item.get_type() == ebooklib.ITEM_DOCUMENT:
                ordered_items.append(item)

        if not ordered_items:
            ordered_items = list(raw_book.get_items_of_type(ebooklib.ITEM_DOCUMENT))

        chapters: list[Chapter] = []
        for item in ordered_items:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
                soup = BeautifulSoup(item.get_content(), "lxml")

            # Strip non-prose tags (scripts, styles, nav bars, footnote markers)
            for tag in soup(["script", "style", "nav", "sup"]):
                tag.decompose()

            # Replace block-level code listings (<pre> or multi-line <code>) with a brief spoken cue
            if skip_code:
                for pre in soup.find_all("pre"):
                    pre.replace_with(f"\n\n{CODE_OMITTED_CUE}\n\n")
                for code_tag in soup.find_all("code"):
                    code_text = code_tag.get_text()
                    if "\n" in code_text or len(code_text) > 120:
                        code_tag.replace_with(f"\n\n{CODE_OMITTED_CUE}\n\n")

            chapter_title = _extract_title_from_soup(soup, f"Chapter {len(chapters) + 1}")
            if chapter_title.lower().strip() in _SKIP_TITLE_KEYWORDS:
                continue

            raw_text = soup.get_text(separator="\n")
            cleaned = clean_text(raw_text, skip_code=skip_code)
            if len(cleaned.split()) < self.min_chapter_words:
                continue

            chapters.append(
                Chapter(
                    index=len(chapters) + 1,
                    title=chapter_title,
                    text=cleaned,
                )
            )

        if not chapters:
            raise IngestionError(
                f"EPUB '{path.name}' yielded no readable chapters (min {self.min_chapter_words} words)."
            )

        return Book(
            title=title,
            author=author,
            chapters=chapters,
            source_path=path,
            language=language,
            cover_bytes=cover_bytes,
            cover_ext=cover_ext,
        )
