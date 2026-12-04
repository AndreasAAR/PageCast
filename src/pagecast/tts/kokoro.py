"""Kokoro-ONNX adapter for fast, offline CPU neural TTS (optional extra: `kokoro`)."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

from pagecast.exceptions import TTSError
from pagecast.models import VoiceInfo

# Curated popular Kokoro v1.0 voices
_BUILTIN_KOKORO_VOICES = [
    VoiceInfo(id="af_heart", name="Heart (US Female)", language="en-us", gender="Female", engine="kokoro"),
    VoiceInfo(id="af_bella", name="Bella (US Female)", language="en-us", gender="Female", engine="kokoro"),
    VoiceInfo(id="am_michael", name="Michael (US Male)", language="en-us", gender="Male", engine="kokoro"),
    VoiceInfo(id="am_fenrir", name="Fenrir (US Male)", language="en-us", gender="Male", engine="kokoro"),
    VoiceInfo(id="bf_emma", name="Emma (UK Female)", language="en-gb", gender="Female", engine="kokoro"),
    VoiceInfo(id="bm_george", name="George (UK Male)", language="en-gb", gender="Male", engine="kokoro"),
]


class KokoroTTSEngine:
    """Local offline neural TTS using Kokoro-82M via ONNX Runtime."""

    name = "kokoro"
    default_voice = "af_heart"
    max_chars_per_chunk = 900
    audio_extension = ".wav"

    def __init__(
        self,
        model_path: str | Path | None = None,
        voices_path: str | Path | None = None,
        lang: str = "en-us",
    ) -> None:
        self.model_path = Path(
            model_path or os.environ.get("PAGECAST_KOKORO_MODEL", "models/kokoro-v1.0.onnx")
        )
        self.voices_path = Path(
            voices_path or os.environ.get("PAGECAST_KOKORO_VOICES", "models/voices-v1.0.bin")
        )
        self.lang = lang
        self._kokoro: Any = None

    def _load_model(self) -> Any:
        if self._kokoro is not None:
            return self._kokoro

        try:
            from kokoro_onnx import Kokoro
        except ImportError as exc:
            raise TTSError(
                "Kokoro engine requires optional dependencies. Install with: uv sync --extra kokoro"
            ) from exc

        if not self.model_path.exists() or not self.voices_path.exists():
            raise TTSError(
                f"Kokoro model files not found at '{self.model_path}' and '{self.voices_path}'. "
                "Download kokoro-v1.0.onnx & voices-v1.0.bin into ./models/ or set "
                "PAGECAST_KOKORO_MODEL and PAGECAST_KOKORO_VOICES."
            )

        self._kokoro = Kokoro(str(self.model_path), str(self.voices_path))
        return self._kokoro

    def _synthesize_sync(self, text: str, output_path: Path, voice: str, speed: float) -> Path:
        try:
            import soundfile as sf
        except ImportError as exc:
            raise TTSError("soundfile is required for Kokoro. Install: uv sync --extra kokoro") from exc

        kokoro = self._load_model()
        samples, sample_rate = kokoro.create(text, voice=voice, speed=speed, lang=self.lang)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(output_path), samples, sample_rate)
        return output_path

    async def synthesize_to_file(
        self,
        text: str,
        output_path: Path,
        *,
        voice: str | None = None,
        speed: float = 1.0,
    ) -> Path:
        selected_voice = voice or self.default_voice
        try:
            return await asyncio.to_thread(self._synthesize_sync, text, output_path, selected_voice, speed)
        except TTSError:
            raise
        except Exception as exc:
            raise TTSError(f"Kokoro synthesis failed ({selected_voice}): {exc}") from exc

    async def list_voices(self, language_prefix: str | None = None) -> list[VoiceInfo]:
        prefix = (language_prefix or "").lower()
        return [v for v in _BUILTIN_KOKORO_VOICES if not prefix or v.language.startswith(prefix)]
