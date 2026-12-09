"""Text normalization, speech-friendly URL/noise cleanup, formula detection, and sentence chunking."""

from __future__ import annotations

import hashlib
import random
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

# Code-block detection for technical books (fenced blocks & code-dense lines)
CODE_OMITTED_CUE = "Code example omitted."
_FENCED_CODE_RE = re.compile(r"```[\s\S]*?```")
_CODE_LINE_HINT_RE = re.compile(
    r"^\s*(?:"
    r"(?:def|class|async\s+def|import|from\s+\w+\s+import|return|elif|except|try:|finally:)\b"
    r"|(?:function|const|let|var|export|interface|type|public|private|static|void)\s+\w+"
    r"|(?:SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM|CREATE\s+TABLE|ALTER\s+TABLE)\b"
    r"|(?:#include|#!/|\$\s+\w+)"
    r"|[{}\[\]();]\s*$"
    r")"
)
_CODE_SYNTAX_CHARS_RE = re.compile(r"[{};=<>()\[\]|\\`]")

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


def _looks_like_code_line(line: str) -> bool:
    """Heuristic check for a standalone line of source code when font metadata is unavailable."""
    stripped = line.strip()
    if not stripped or stripped == CODE_OMITTED_CUE:
        return False
    if _CODE_LINE_HINT_RE.search(stripped):
        return True
    # High density of code punctuation ({ } ; => :: () []) on a relatively short line
    if len(stripped) <= 120:
        syntax_hits = len(_CODE_SYNTAX_CHARS_RE.findall(stripped))
        if syntax_hits >= 4 and (syntax_hits / max(1, len(stripped))) >= 0.08:
            return True
    return False


def strip_code_blocks(text: str, cue: str = CODE_OMITTED_CUE) -> str:
    """Replace fenced and multi-line code listings with a brief spoken cue (deduplicated)."""
    if not text:
        return text

    text = _FENCED_CODE_RE.sub(f"\n\n{cue}\n\n", text)

    out_lines: list[str] = []
    code_run: list[str] = []

    def flush_code_run() -> None:
        if len(code_run) >= 2:
            if not out_lines or out_lines[-1] != cue:
                out_lines.append("")
                out_lines.append(cue)
                out_lines.append("")
        elif code_run:
            out_lines.extend(code_run)
        code_run.clear()

    for line in text.splitlines():
        if _looks_like_code_line(line):
            code_run.append(line)
        else:
            flush_code_run()
            # Deduplicate consecutive omitted cues
            if line.strip() == cue and out_lines and out_lines[-1].strip() == cue:
                continue
            out_lines.append(line)

    flush_code_run()
    return "\n".join(out_lines)


def clean_text(raw_text: str, *, skip_code: bool = True) -> str:
    """Normalize extracted prose for smooth neural TTS narration."""
    if not raw_text:
        return ""

    text = unicodedata.normalize("NFKC", raw_text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.translate(_CHAR_REPLACEMENTS)
    if skip_code:
        text = strip_code_blocks(text)
    text = _HYPHEN_LINEBREAK_RE.sub(r"\1\2", text)

    # Collapse single line breaks inside paragraphs while preserving paragraph breaks (\n\n)
    # and converting decorative divider lines (---, ***, ===) into scene breaks (\n\n\n).
    pieces: list[str] = []
    pending_scene_break = False

    for block in re.split(r"\n\s*\n", text):
        lines: list[str] = []
        block_had_divider = False
        for raw_line in block.split("\n"):
            if _DIVIDER_LINE_RE.match(raw_line):
                block_had_divider = True
                continue
            normalized = _INLINE_WHITESPACE_RE.sub(" ", raw_line).strip()
            if normalized:
                lines.append(normalized)

        joined = " ".join(lines)
        joined = strip_speech_noise(joined)
        joined = _INLINE_WHITESPACE_RE.sub(" ", joined).strip()

        if not joined:
            if block_had_divider and pieces:
                pending_scene_break = True
            continue

        if pieces:
            pieces.append("\n\n\n" if pending_scene_break else "\n\n")
        pieces.append(joined)
        pending_scene_break = block_had_divider

    return "".join(pieces).strip()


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


def _is_dialogue_line(text: str) -> bool:
    """Return True for short spoken-dialogue lines that benefit from a snappier conversational beat."""
    stripped = text.strip()
    return len(stripped) <= 180 and stripped.startswith(('"', "'", "“", "‘"))


def _jitter_ms(base_ms: int, jitter: float, rng: random.Random, min_ms: int = 120) -> int:
    """Apply deterministic organic jitter (±jitter) around `base_ms` to avoid robotic metronomic gaps."""
    if base_ms <= 0:
        return 0
    if jitter <= 0.0:
        return base_ms
    clamped = min(0.4, max(0.0, jitter))
    factor = rng.uniform(1.0 - clamped, 1.0 + clamped)
    return max(min_ms, int(round(base_ms * factor)))


def plan_chapter_segments(
    text: str,
    *,
    max_chars: int = 1800,
    paragraph_pause_ms: int = 500,
    scene_break_pause_ms: int = 2000,
    pause_jitter: float = 0.15,
    seed_key: str = "",
) -> tuple[list[str], list[int]]:
    """Split chapter prose into segments and compute organic, context-aware inter-segment pauses.

    - Scene breaks (`\\n\\n\\n`, preserved from `---` / `* * *`) get a reflective `scene_break_pause_ms`.
    - Short back-and-forth dialogue lines get a tighter (~0.58x) conversational beat.
    - Sub-splits inside an overly long paragraph get a subtle (~0.35x) mid-paragraph breath.
    - Every pause receives deterministic organic jitter (`±pause_jitter`) so pacing feels human.
    """
    cleaned = clean_text(text)
    if not cleaned:
        return [], []

    seed_bytes = hashlib.sha256(f"{seed_key}|{cleaned[:120]}".encode()).digest()
    rng = random.Random(int.from_bytes(seed_bytes[:8], "big"))

    segments: list[str] = []
    pauses_ms: list[int] = []

    scenes = [s.strip() for s in cleaned.split("\n\n\n") if s.strip()]
    for scene_idx, scene in enumerate(scenes):
        paragraphs = [p.strip() for p in scene.split("\n\n") if p.strip()]
        for para_idx, para in enumerate(paragraphs):
            sub_chunks = chunk_paragraphs(para, max_chars=max_chars)
            for sub_idx, chunk in enumerate(sub_chunks):
                if segments:
                    if sub_idx > 0:
                        # Subtle mid-paragraph breath when a long paragraph was sub-split
                        base = int(round(paragraph_pause_ms * 0.35))
                    elif para_idx == 0 and scene_idx > 0:
                        # Full reflective pause across a scene break
                        base = scene_break_pause_ms
                    else:
                        prev_text = segments[-1]
                        if _is_dialogue_line(prev_text) and _is_dialogue_line(chunk):
                            # Tighter conversational beat between dialogue exchanges
                            base = int(round(paragraph_pause_ms * 0.58))
                        elif len(prev_text) > 360:
                            # Slightly fuller breath after a long dense paragraph
                            base = int(round(paragraph_pause_ms * 1.1))
                        elif len(prev_text) < 90:
                            base = int(round(paragraph_pause_ms * 0.85))
                        else:
                            base = paragraph_pause_ms

                    pauses_ms.append(_jitter_ms(base, pause_jitter, rng))
                segments.append(chunk)

    return segments, pauses_ms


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
