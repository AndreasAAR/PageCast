"""Tests for text normalization, de-hyphenation, chunking, and chapter range parsing."""

from pathlib import Path

import pytest

from pagecast.ingestion.cleaner import (
    apply_glossary,
    chunk_paragraphs,
    chunk_text,
    clean_text,
    contains_math_or_formula,
    load_glossary,
    normalize_heading_for_speech,
    parse_chapter_selection,
    plan_chapter_segments,
)


def test_clean_text_dehyphenates_and_normalizes() -> None:
    raw = "An extra-\nordinary\u00a0journey with \ufb01ne \u201cquotes\u201d.\n\nSecond\nline."
    cleaned = clean_text(raw)
    assert "extraordinary journey" in cleaned
    assert 'fine "quotes".' in cleaned
    assert "Second line." in cleaned


def test_clean_text_shortens_urls_to_bare_host() -> None:
    raw = (
        "See https://www.docs.python.org/3/library/re.html?highlight=sub#match "
        "or http://sub.example.com/path/to/page, and www.gutenberg.org/ebooks/11."
    )
    cleaned = clean_text(raw)
    assert "docs.python.org" in cleaned
    assert "sub.example.com," in cleaned
    assert "gutenberg.org." in cleaned
    assert "https://" not in cleaned
    assert "http://" not in cleaned
    assert "www." not in cleaned
    assert "/library/" not in cleaned


def test_clean_text_strips_citations_and_dividers() -> None:
    raw = (
        "Relativity changed physics [1] and modern astronomy [12, 14–18].\n\n"
        "--------\n\n"
        "* * * *\n\n"
        "Next section begins cleanly."
    )
    cleaned = clean_text(raw)
    assert "[1]" not in cleaned
    assert "[12, 14–18]" not in cleaned
    assert "---" not in cleaned
    assert "* * *" not in cleaned
    assert "Relativity changed physics and modern astronomy." in cleaned
    assert "Next section begins cleanly." in cleaned


def test_contains_math_or_formula_detector() -> None:
    assert contains_math_or_formula("Einstein showed that $E = mc^2$ governs mass-energy.")
    assert contains_math_or_formula(r"The ratio is given by \frac{a}{b}.")
    assert contains_math_or_formula("For large n, the integral ∫ f(x) dx ≈ 1.")
    assert contains_math_or_formula("We compute f(x) = 3x^2 + 2x - 1.")
    # Normal narrative prose must NOT trigger LLM escalation
    assert not contains_math_or_formula(
        "In 1924, Clara sailed 40 miles north-east and recorded three bright stars."
    )


def test_chunk_paragraphs_preserves_breaks_and_normalizes_headings() -> None:
    text = "First paragraph here.\n\nSecond paragraph here.\n\nThird paragraph here."
    segs = chunk_paragraphs(text, max_chars=500)
    assert segs == ["First paragraph here.", "Second paragraph here.", "Third paragraph here."]
    assert normalize_heading_for_speech("CHAPTER ONE: THE VOYAGE") == "Chapter One: The Voyage"
    assert normalize_heading_for_speech("Chapter 1: Departure") == "Chapter 1: Departure"


def test_pronunciation_glossary_load_and_apply(tmp_path: Path) -> None:
    toml_path = tmp_path / "pronunciations.toml"
    toml_path.write_text(
        '[pronunciations]\nPyMuPDF = "pie mew P D F"\nSQL = "sequel"\n',
        encoding="utf-8",
    )
    glossary = load_glossary(toml_path)
    assert glossary == {"PyMuPDF": "pie mew P D F", "SQL": "sequel"}

    spoken = apply_glossary("We parse PDFs with pymupdf and query SQL databases (not MySQL).", glossary)
    assert "pie mew P D F" in spoken
    assert "query sequel databases" in spoken
    # Whole-word boundary prevents corrupting 'MySQL'
    assert "MySQL" in spoken


def test_plan_chapter_segments_scene_breaks_dialogue_and_jitter() -> None:
    raw = (
        '"Wait," Clara whispered.\n\n'
        '"Did you hear that?" asked Leo.\n\n'
        "The lantern flickered in the cold harbor wind as they watched the fog roll across the pier.\n\n"
        "* * *\n\n"
        "Hours later, the sun rose over a calm sea."
    )
    segs, pauses = plan_chapter_segments(
        raw,
        paragraph_pause_ms=600,
        scene_break_pause_ms=2000,
        pause_jitter=0.15,
        seed_key="ch1",
    )
    assert len(segs) == 4
    assert len(pauses) == 3
    # Dialogue-to-dialogue beat should be tighter than a normal paragraph pause
    assert pauses[0] < 450
    # Scene break (* * *) should get a long reflective pause (~2000ms ±15%)
    assert 1650 <= pauses[2] <= 2350

    # Deterministic: same seed produces exact same organic pauses
    _, pauses_repeat = plan_chapter_segments(
        raw,
        paragraph_pause_ms=600,
        scene_break_pause_ms=2000,
        pause_jitter=0.15,
        seed_key="ch1",
    )
    assert pauses == pauses_repeat


def test_strip_code_blocks_fenced_and_multiline() -> None:
    raw = (
        "Here is how you cache responses in Python.\n\n"
        "```python\n"
        "import functools\n"
        "@functools.lru_cache(maxsize=128)\n"
        "def fetch(key: str) -> str:\n"
        "    return key.upper()\n"
        "```\n\n"
        "Notice how clean the decorator is.\n\n"
        "def second_example(x):\n"
        "    return x * 2\n\n"
        "And normal prose continues smoothly."
    )
    cleaned = clean_text(raw, skip_code=True)
    assert "Code example omitted." in cleaned
    assert "lru_cache" not in cleaned
    assert "second_example" not in cleaned
    assert "Here is how you cache responses in Python." in cleaned
    assert "And normal prose continues smoothly." in cleaned

    kept = clean_text(raw, skip_code=False)
    assert "second_example" in kept


def test_chunk_text_respects_max_chars_and_sentences() -> None:
    text = (
        "First sentence is short. "
        "Second sentence adds a bit more length to test splitting. "
        "Third sentence should land cleanly in the next chunk without mid-word breaks."
    )
    chunks = chunk_text(text, max_chars=90)
    assert len(chunks) >= 2
    assert all(len(c) <= 90 for c in chunks)
    joined = " ".join(chunks)
    assert "First sentence" in joined
    assert "Third sentence" in joined


def test_parse_chapter_selection() -> None:
    assert parse_chapter_selection(None, 5) == [1, 2, 3, 4, 5]
    assert parse_chapter_selection("all", 3) == [1, 2, 3]
    assert parse_chapter_selection("1-2, 4", 5) == [1, 2, 4]

    with pytest.raises(ValueError):
        parse_chapter_selection("4-2", 5)

    with pytest.raises(ValueError):
        parse_chapter_selection("99", 5)
