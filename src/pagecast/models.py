"""Core domain models shared across ingestion, TTS, audio assembly, CLI, and Web UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal


@dataclass(slots=True)
class Chapter:
    """A single ordered chapter extracted from a book."""

    index: int  # 1-based chapter number
    title: str
    text: str

    @property
    def word_count(self) -> int:
        return len(self.text.split())

    @property
    def estimated_minutes(self) -> float:
        # Average audiobook narration pace is ~155 words per minute.
        return round(self.word_count / 155.0, 2)


@dataclass(slots=True)
class Book:
    """Parsed book metadata, chapters, and optional cover image bytes."""

    title: str
    author: str
    chapters: list[Chapter]
    source_path: Path
    language: str = "en"
    cover_bytes: bytes | None = None
    cover_ext: str = ".jpg"

    @property
    def total_words(self) -> int:
        return sum(ch.word_count for ch in self.chapters)

    @property
    def estimated_minutes(self) -> float:
        return round(self.total_words / 155.0, 2)


@dataclass(slots=True)
class VoiceInfo:
    """Metadata describing an available TTS voice."""

    id: str
    name: str
    language: str
    gender: str = "unknown"
    engine: str = ""


@dataclass(slots=True)
class ConversionConfig:
    """Configuration for converting a book into an audiobook."""

    engine: str = "edge"
    voice: str | None = None
    speed: float = 0.94
    output_format: Literal["m4b", "mp3"] = "m4b"
    chapter_indices: list[int] | None = None  # 1-based; None = all chapters
    cache_dir: Path | None = None
    max_concurrency: int = 3
    announce_chapters: bool = True
    paragraph_pause_ms: int = 650
    title_pause_ms: int = 1400
    scene_break_pause_ms: int = 2000
    chapter_pause_ms: int = 2200
    pause_jitter: float = 0.15
    normalize_audio: bool = True
    warm_mastering: bool = True
    ambience: Literal["none", "room", "rain"] = "rain"
    skip_code: bool = True
    llm_clean: bool = False
    llm_model: str | None = None
    llm_base_url: str | None = None
    llm_api_key: str | None = None
    glossary: dict[str, str] = field(default_factory=dict)
    extra_engine_options: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class ProgressEvent:
    """Progress update emitted during conversion."""

    stage: Literal["ingesting", "synthesizing", "building", "done", "error"]
    message: str
    completed_steps: int = 0
    total_steps: int = 0
    current_chapter: str = ""

    @property
    def percent(self) -> float:
        if self.total_steps <= 0:
            return 0.0
        return round(min(100.0, (self.completed_steps / self.total_steps) * 100.0), 1)


@dataclass(slots=True)
class ConversionResult:
    """Final output summary returned after a successful conversion."""

    output_path: Path
    book_title: str
    author: str
    chapters_converted: int
    duration_seconds: float
    cache_hits: int
    chunks_synthesized: int
