"""Layout-aware PDF parser using PyMuPDF (fitz)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pymupdf

from pagecast.exceptions import IngestionError
from pagecast.ingestion.cleaner import CODE_OMITTED_CUE, clean_text
from pagecast.models import Book, Chapter

_MONOSPACE_FONT_TOKENS = (
    "mono",
    "courier",
    "consolas",
    "menlo",
    "inconsolata",
    "fira",
    "jetbrains",
    "sourcecode",
    "typewriter",
    "fixed",
    "cmtt",
    "lucideconsole",
    "lucidaconsole",
    "andale",
    "hack",
)


def _is_monospace_font(font_name: str) -> bool:
    low = font_name.lower().replace(" ", "").replace("-", "")
    return any(tok in low for tok in _MONOSPACE_FONT_TOKENS)


def _extract_page_lines(page: pymupdf.Page, *, skip_code: bool) -> list[str]:
    """Extract text lines from a PDF page, collapsing monospace code blocks when skip_code=True."""
    if not skip_code:
        return [ln for ln in page.get_text("text").splitlines() if ln.strip()]

    raw_dict = page.get_text("dict")
    extracted: list[str] = []
    mono_run: list[str] = []

    def flush_mono_run() -> None:
        if len(mono_run) >= 2:
            if not extracted or extracted[-1] != CODE_OMITTED_CUE:
                extracted.append(CODE_OMITTED_CUE)
        elif mono_run:
            extracted.extend(mono_run)
        mono_run.clear()

    for block in raw_dict.get("blocks", []):
        if block.get("type") != 0:  # 0 = text block
            continue
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            line_text = "".join(s.get("text", "") for s in spans).strip()
            if not line_text:
                continue

            total_chars = sum(len(s.get("text", "").strip()) for s in spans)
            mono_chars = sum(
                len(s.get("text", "").strip()) for s in spans if _is_monospace_font(s.get("font", ""))
            )
            is_mono_line = total_chars > 0 and (mono_chars / total_chars) >= 0.75

            if is_mono_line:
                mono_run.append(line_text)
            else:
                flush_mono_run()
                extracted.append(line_text)

    flush_mono_run()
    return extracted


def _detect_repeated_margin_lines(page_lines: list[list[str]], min_ratio: float = 0.4) -> set[str]:
    """Identify recurring running headers/footers appearing on >= min_ratio of pages."""
    if len(page_lines) < 3:
        return set()

    counts: Counter[str] = Counter()
    for lines in page_lines:
        if not lines:
            continue
        candidates = {lines[0].strip(), lines[-1].strip()}
        for cand in candidates:
            if cand and len(cand) <= 100:
                counts[cand] += 1

    threshold = max(2, int(len(page_lines) * min_ratio))
    return {line for line, count in counts.items() if count >= threshold}


def _strip_page_artifacts(lines: list[str], repeated_margins: set[str]) -> str:
    """Remove standalone page numbers and detected running headers/footers."""
    cleaned_lines: list[str] = []
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        is_edge = idx == 0 or idx == len(lines) - 1
        if is_edge and (stripped in repeated_margins or stripped.isdigit()):
            continue
        cleaned_lines.append(stripped)
    return "\n".join(cleaned_lines)


class PdfParser:
    """Parses PDF books using PyMuPDF with TOC-based chapter splitting and header/footer cleanup."""

    fallback_pages_per_chapter: int = 10
    min_chapter_words: int = 15

    def parse(self, path: Path, *, skip_code: bool = True) -> Book:
        try:
            doc = pymupdf.open(str(path))
        except Exception as exc:
            raise IngestionError(f"Failed to open PDF '{path}': {exc}") from exc

        try:
            if doc.page_count == 0:
                raise IngestionError(f"PDF '{path.name}' has 0 pages.")

            meta = doc.metadata or {}
            title = (meta.get("title") or "").strip() or path.stem
            author = (meta.get("author") or "").strip() or "Unknown Author"

            raw_page_lines: list[list[str]] = [_extract_page_lines(page, skip_code=skip_code) for page in doc]

            repeated = _detect_repeated_margin_lines(raw_page_lines)
            page_texts = [_strip_page_artifacts(lines, repeated) for lines in raw_page_lines]

            # Build chapters from PDF outline/bookmarks if available
            toc = doc.get_toc(simple=True)  # list of [level, title, page_1_based]
            top_toc = [entry for entry in toc if entry[0] == 1 and 1 <= entry[2] <= doc.page_count]

            chapters: list[Chapter] = []
            if top_toc:
                for i, (_level, ch_title, start_page) in enumerate(top_toc):
                    end_page = top_toc[i + 1][2] - 1 if i + 1 < len(top_toc) else doc.page_count
                    if end_page < start_page:
                        end_page = start_page
                    joined = "\n\n".join(page_texts[start_page - 1 : end_page])
                    cleaned = clean_text(joined, skip_code=skip_code)
                    if len(cleaned.split()) >= self.min_chapter_words:
                        chapters.append(
                            Chapter(
                                index=len(chapters) + 1,
                                title=ch_title.strip() or f"Chapter {len(chapters) + 1}",
                                text=cleaned,
                            )
                        )
            else:
                # Fallback: group pages into balanced sections
                step = self.fallback_pages_per_chapter
                for start in range(0, doc.page_count, step):
                    end = min(start + step, doc.page_count)
                    joined = "\n\n".join(page_texts[start:end])
                    cleaned = clean_text(joined, skip_code=skip_code)
                    if len(cleaned.split()) >= self.min_chapter_words:
                        label = f"Pages {start + 1}–{end}" if doc.page_count > step else title
                        chapters.append(Chapter(index=len(chapters) + 1, title=label, text=cleaned))

            if not chapters:
                raise IngestionError(
                    f"PDF '{path.name}' yielded no readable text (it may be scanned images without OCR)."
                )

            # Render page 1 as cover art thumbnail
            cover_bytes: bytes | None = None
            try:
                pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(1.2, 1.2), alpha=False)
                cover_bytes = pix.tobytes("jpeg")
            except Exception:
                cover_bytes = None

            return Book(
                title=title,
                author=author,
                chapters=chapters,
                source_path=path,
                cover_bytes=cover_bytes,
                cover_ext=".jpg",
            )
        finally:
            doc.close()
