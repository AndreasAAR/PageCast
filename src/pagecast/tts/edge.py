"""Edge-TTS adapter (free Microsoft neural voices, no API key required)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import edge_tts

from pagecast.exceptions import TTSError
from pagecast.models import VoiceInfo


def _speed_to_edge_rate(speed: float) -> str:
    """Convert a float multiplier (e.g. 1.15, 0.9) to Edge-TTS rate string ('+15%', '-10%')."""
    clamped = max(0.5, min(2.0, speed))
    pct = round((clamped - 1.0) * 100)
    return f"{pct:+d}%"


class EdgeTTSEngine:
    """Free neural TTS backed by Microsoft Edge's online speech service."""

    name = "edge"
    default_voice = "en-HK-YanNeural"
    max_chars_per_chunk = 2200
    audio_extension = ".mp3"
    chunk_timeout_seconds: float = 45.0
    max_retries: int = 3

    async def synthesize_to_file(
        self,
        text: str,
        output_path: Path,
        *,
        voice: str | None = None,
        speed: float = 1.0,
    ) -> Path:
        selected_voice = voice or self.default_voice
        rate = _speed_to_edge_rate(speed)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                communicate = edge_tts.Communicate(text=text, voice=selected_voice, rate=rate)
                await asyncio.wait_for(
                    communicate.save(str(output_path)),
                    timeout=self.chunk_timeout_seconds,
                )
                return output_path
            except Exception as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    await asyncio.sleep(min(4.0, 0.75 * (2 ** (attempt - 1))))

        raise TTSError(
            f"Edge-TTS synthesis failed after {self.max_retries} attempts ({selected_voice}): {last_exc}"
        ) from last_exc

    async def list_voices(self, language_prefix: str | None = None) -> list[VoiceInfo]:
        try:
            raw_voices = await edge_tts.list_voices()
        except Exception as exc:
            raise TTSError(f"Failed to list Edge-TTS voices: {exc}") from exc

        voices: list[VoiceInfo] = []
        prefix = (language_prefix or "").lower()
        for v in raw_voices:
            locale = v.get("Locale", "")
            if prefix and not locale.lower().startswith(prefix):
                continue
            voices.append(
                VoiceInfo(
                    id=v["ShortName"],
                    name=v.get("FriendlyName", v["ShortName"]),
                    language=locale,
                    gender=v.get("Gender", "unknown"),
                    engine=self.name,
                )
            )
        return voices
