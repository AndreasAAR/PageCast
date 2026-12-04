"""Protocol definition for pluggable TTS engines."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from pagecast.models import VoiceInfo


class TTSEngine(Protocol):
    """Interface that all PageCast TTS backends implement."""

    name: str
    default_voice: str
    max_chars_per_chunk: int
    audio_extension: str  # e.g. ".mp3" or ".wav"

    async def synthesize_to_file(
        self,
        text: str,
        output_path: Path,
        *,
        voice: str | None = None,
        speed: float = 1.0,
    ) -> Path:
        """Synthesize `text` into an audio file at `output_path` and return the path."""
        ...

    async def list_voices(self, language_prefix: str | None = None) -> list[VoiceInfo]:
        """Return available voices for this engine, optionally filtered by language prefix."""
        ...
