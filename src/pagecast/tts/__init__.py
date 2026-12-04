"""TTS engine registry and factory."""

from __future__ import annotations

from typing import Any

from pagecast.exceptions import TTSError
from pagecast.tts.base import TTSEngine
from pagecast.tts.edge import EdgeTTSEngine
from pagecast.tts.kokoro import KokoroTTSEngine
from pagecast.tts.mock import MockTTSEngine
from pagecast.tts.openai_tts import OpenAITTSEngine

AVAILABLE_ENGINES: dict[str, type[Any]] = {
    "edge": EdgeTTSEngine,
    "kokoro": KokoroTTSEngine,
    "openai": OpenAITTSEngine,
    "mock": MockTTSEngine,
}


def create_engine(name: str, **kwargs: Any) -> TTSEngine:
    """Instantiate a registered TTS engine by name."""
    key = name.strip().lower()
    cls = AVAILABLE_ENGINES.get(key)
    if cls is None:
        valid = ", ".join(sorted(AVAILABLE_ENGINES))
        raise TTSError(f"Unknown TTS engine '{name}'. Available engines: {valid}")
    return cls(**kwargs)


__all__ = [
    "AVAILABLE_ENGINES",
    "EdgeTTSEngine",
    "KokoroTTSEngine",
    "MockTTSEngine",
    "OpenAITTSEngine",
    "TTSEngine",
    "create_engine",
]
