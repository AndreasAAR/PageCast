"""Text normalization, speech-friendly URL/noise cleanup, formula detection, and sentence chunking."""

from __future__ import annotations

import re
import tomllib
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

# Common ligatures and typographic characters that trip up TTS models
_CHAR_REPLACEMENTS = str.maketrans(
    {
        "\u00a0": " ",  # non-breaking space
        "\u200b": "",  # zero-width space
        "\ufeff": "",  # BOM
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": " - ",
        "\u2014": " — ",
        "\u2026": "...",
        "\ufb01": "fi",
        "\ufb02": "fl",
        "\ufb00": "ff",
        "\ufb03": "ffi",
        "\ufb04": "ffl",
    }
)

# Rejoin words hyphenated across line breaks (e.g. "extra-\nordinary" -> "extraordinary")
_HYPHEN_LINEBREAK_RE = re.compile(r"([A-Za-z])-\s*\n\s*([a-z])")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_INLINE_WHITESPACE_RE = re.compile(r"[ \t]+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?…])\s+(?=[A-Z\"'(\[0-9])")

# Speech-unfriendly artifacts
_URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>()\"']+")
_TRAILING_PUNCT_RE = re.compile(r"[.,;:!?)\]]+$")
# Numeric footnotes and citation clusters: [1], [12, 14], [3-6], [1, 4–7]
_CITATION_BRACKET_RE = re.compile(r"\s*\[\s*\d+(?:\s*[-–—,]\s*\d+)*\s*\]")
# Decorative divider lines: ---, ***, ===, ___, * * *
_DIVIDER_LINE_RE = re.compile(r"^\s*(?:[-=_*•·~]\s*){3,}$")

# Formula / math detection heuristics for selective LLM escalation
_LATEX_RE = re.compile(
    r"(?:\$\$?.+?\$\$?|\\(?:frac|sum|int|sqrt|prod|lim|log|sin|cos|tan|alpha|beta|gamma|delta|"
    r"theta|lambda|sigma|omega|pi|mu|cdot|times|leq|geq|neq|approx|infty|partial)\b|[A-Za-z0-9]\^\{?[-+]?[A-Za-z0-9]+\}?)"
)
_UNICODE_MATH_RE = re.compile(r"[∑∫√∞≈≠≤≥±∂∇∈∉∀∃⇒⇔∏∝⊂⊃∪∩]")
_EQUATION_RE = re.compile(
    r"(?:\b[A-Za-z](?:\([A-Za-z0-9,\s]+\))?\s*=\s*[^\n]{1,60}?[+\-*/^√∑∫]|\b[A-Za-z0-9]+\s*\^\s*[A-Za-z0-9]+)"
)


def shorten_url_for_speech(match: re.Match[str]) -> str:
    """Rewrite a full URL to its bare domain/subdomain (e.g. https://www.docs.x.com/a/b -> docs.x.com)."""
    raw = match.group(0)
    trailing = ""
    punct_match = _TRAILING_PUNCT_RE.search(raw)
    if punct_match:
        trailing = punct_match.group(0)
        raw = raw[: punct_match.start()]

    candidate = raw if raw.lower().startswith(("http://", "https://")) else f"https://{raw}"
    parsed = urlparse(candidate)
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]

    if not host:
        return match.group(0)
    return f"{host}{trailing}"


def strip_speech_noise(text: str) -> str:
    """Deterministically clean URLs, bracketed footnotes/citations, and ASCII dividers."""
    text = _URL_RE.sub(shorten_url_for_speech, text)
    text = _CITATION_BRACKET_RE.sub("", text)
    return text


def contains_math_or_formula(text: str) -> bool:
    """Return True if a paragraph likely contains math formulas/equations that benefit from LLM verbalization."""
    if not text or len(text) < 3:
        return False
    return bool(_LATEX_RE.search(text) or _UNICODE_MATH_RE.search(text) or _EQUATION_RE.search(text))


def clean_text(raw_text: str) -> str:
    """Normalize extracted prose for smooth neural TTS narration."""
    if not raw_text:
        return ""

    text = unicodedata.normalize("NFKC", raw_text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.translate(_CHAR_REPLACEMENTS)
    text = _HYPHEN_LINEBREAK_RE.sub(r"\1\2", text)

    # Collapse single line breaks inside paragraphs while preserving paragraph breaks
    # and dropping decorative divider lines (---, ***, ===)
    paragraphs: list[str] = []
    for block in re.split(r"\n\s*\n", text):
        lines = []
        for raw_line in block.split("\n"):
            if _DIVIDER_LINE_RE.match(raw_line):
                continue
            normalized = _INLINE_WHITESPACE_RE.sub(" ", raw_line).strip()
            if normalized:
                lines.append(normalized)
        joined = " ".join(lines)
        joined = strip_speech_noise(joined)
        joined = _INLINE_WHITESPACE_RE.sub(" ", joined).strip()
        if joined:
            paragraphs.append(joined)

    cleaned = "\n\n".join(paragraphs)
    return _MULTI_NEWLINE_RE.sub("\n\n", cleaned).strip()


def _split_long_sentence(sentence: str, max_chars: int) -> list[str]:
    """Split an overly long sentence on clause boundaries or word boundaries."""
    if len(sentence) <= max_chars:
        return [sentence]

    parts: list[str] = []
    remaining = sentence.strip()
    while len(remaining) > max_chars:
        window = remaining[:max_chars]
        # Prefer splitting at a semicolon, comma, or em-dash near the end of the window
        cut = max(window.rfind("; "), window.rfind(", "), window.rfind(" — "))
        if cut < max_chars // 3:
            cut = window.rfind(" ")
        if cut <= 0:
            cut = max_chars
        else:
            cut += 1
        parts.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    if remaining:
        parts.append(remaining)
    return parts


def load_glossary(path: str | Path) -> dict[str, str]:
    """Load a TOML pronunciation glossary ([pronunciations] table or top-level string pairs)."""
    glossary_path = Path(path)
    data = tomllib.loads(glossary_path.read_text(encoding="utf-8"))
    raw = data.get("pronunciations", data)
    if not isinstance(raw, dict):
        raise ValueError(f"Glossary '{glossary_path}' must map terms to spoken strings.")
    return {str(k).strip(): str(v).strip() for k, v in raw.items() if str(k).strip()}


def apply_glossary(text: str, glossary: dict[str, str]) -> str:
    """Apply whole-word, case-insensitive pronunciation replacements before TTS synthesis."""
    if not text or not glossary:
        return text
    # Sort longer terms first so multi-word entries match before single-word prefixes
    result = text
    for term in sorted(glossary, key=len, reverse=True):
        spoken = glossary[term]
        pattern = re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)
        result = pattern.sub(spoken, result)
    return result


def normalize_heading_for_speech(heading: str) -> str:
    """Convert ALL-CAPS chapter headings to Title Case so TTS doesn't shout or spell words."""
    stripped = heading.strip()
    if not stripped:
        return stripped
    letters = [c for c in stripped if c.isalpha()]
    if len(letters) >= 4 and all(c.isupper() for c in letters):
        return stripped.title()
    return stripped


def chunk_paragraphs(text: str, max_chars: int = 1800) -> list[str]:
    """Split text into paragraph-preserving segments so TTS gets authentic pauses between paragraphs.

    Each paragraph becomes its own segment (or multiple sentence-aligned segments if it exceeds
    `max_chars`), preventing neural TTS engines from flattening paragraph breaks into a wall of speech.
    """
    cleaned = clean_text(text)
    if not cleaned:
        return []

    segments: list[str] = []
    for paragraph in cleaned.split("\n\n"):
        para = paragraph.strip()
        if not para:
            continue
        if len(para) <= max_chars:
            segments.append(para)
            continue

        # Sub-split overly long paragraphs cleanly on sentence boundaries
        current = ""
        for raw_sentence in _SENTENCE_SPLIT_RE.split(para):
            for piece in _split_long_sentence(raw_sentence.strip(), max_chars):
                if not piece:
                    continue
                if not current:
                    current = piece
                elif len(current) + 1 + len(piece) <= max_chars:
                    current = f"{current} {piece}"
                else:
                    segments.append(current)
                    current = piece
        if current.strip():
            segments.append(current.strip())

    return segments


def chunk_text(text: str, max_chars: int = 1800) -> list[str]:
    """Split text into sentence-aligned chunks, each at most `max_chars` characters."""
    cleaned = clean_text(text)
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    chunks: list[str] = []
    current = ""

    for paragraph in cleaned.split("\n\n"):
        sentences = _SENTENCE_SPLIT_RE.split(paragraph)
        for raw_sentence in sentences:
            for piece in _split_long_sentence(raw_sentence.strip(), max_chars):
                if not piece:
                    continue
                if not current:
                    current = piece
                elif len(current) + 1 + len(piece) <= max_chars:
                    current = f"{current} {piece}"
                else:
                    chunks.append(current)
                    current = piece

        # Preserve a natural paragraph pause marker if we continue into the next paragraph
        if current and len(current) + 2 <= max_chars:
            current = f"{current}\n\n"

    if current.strip():
        chunks.append(current.strip())

    return [c.strip() for c in chunks if c.strip()]


def parse_chapter_selection(spec: str | None, total_chapters: int) -> list[int]:
    """Parse a 1-based chapter selection string like '1-3,5,8-10' into sorted unique indices."""
    if not spec or spec.strip().lower() == "all":
        return list(range(1, total_chapters + 1))

    selected: set[int] = set()
    for token in spec.split(","):
        token = token.strip()
        if not token:
            continue
        if "-" in token:
            start_s, end_s = token.split("-", 1)
            start, end = int(start_s.strip()), int(end_s.strip())
            if start > end:
                raise ValueError(f"Invalid chapter range '{token}': start > end")
            for idx in range(start, end + 1):
                if 1 <= idx <= total_chapters:
                    selected.add(idx)
        else:
            idx = int(token)
            if 1 <= idx <= total_chapters:
                selected.add(idx)

    if not selected:
        raise ValueError(f"Chapter selection '{spec}' matched no chapters (book has {total_chapters}).")
    return sorted(selected)
