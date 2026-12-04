"""OpenAI TTS adapter (optional extra: `openai`, requires OPENAI_API_KEY)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from pagecast.exceptions import TTSError
from pagecast.models import VoiceInfo

_OPENAI_VOICES = [
    VoiceInfo(id="alloy", name="Alloy", language="multilingual", gender="Neutral", engine="openai"),
    VoiceInfo(id="ash", name="Ash", language="multilingual", gender="Male", engine="openai"),
    VoiceInfo(id="coral", name="Coral", language="multilingual", gender="Female", engine="openai"),
    VoiceInfo(id="echo", name="Echo", language="multilingual", gender="Male", engine="openai"),
    VoiceInfo(id="fable", name="Fable", language="multilingual", gender="Neutral", engine="openai"),
    VoiceInfo(id="nova", name="Nova", language="multilingual", gender="Female", engine="openai"),
    VoiceInfo(id="onyx", name="Onyx", language="multilingual", gender="Male", engine="openai"),
    VoiceInfo(id="sage", name="Sage", language="multilingual", gender="Female", engine="openai"),
    VoiceInfo(id="shimmer", name="Shimmer", language="multilingual", gender="Female", engine="openai"),
]


class OpenAITTSEngine:
    """Commercial cloud TTS backed by OpenAI's Audio Speech API."""

    name = "openai"
    default_voice = "alloy"
    max_chars_per_chunk = 3800
    audio_extension = ".mp3"

    def __init__(self, model: str = "tts-1", api_key: str | None = None) -> None:
        self.model = model
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        self._client: Any = None

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            from openai import AsyncOpenAI
        except ImportError as exc:
            raise TTSError(
                "OpenAI engine requires optional dependencies. Install with: uv sync --extra openai"
            ) from exc

        if not self.api_key:
            raise TTSError("OPENAI_API_KEY environment variable is not set.")

        self._client = AsyncOpenAI(api_key=self.api_key)
        return self._client

    async def synthesize_to_file(
        self,
        text: str,
        output_path: Path,
        *,
        voice: str | None = None,
        speed: float = 1.0,
    ) -> Path:
        client = self._get_client()
        selected_voice = voice or self.default_voice
        clamped_speed = max(0.25, min(4.0, speed))
        output_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            response = await client.audio.speech.create(
                model=self.model,
                voice=selected_voice,
                input=text,
                speed=clamped_speed,
                response_format="mp3",
            )
            output_path.write_bytes(response.content)
        except Exception as exc:
            raise TTSError(f"OpenAI TTS synthesis failed ({selected_voice}): {exc}") from exc
        return output_path

    async def list_voices(self, language_prefix: str | None = None) -> list[VoiceInfo]:
        return list(_OPENAI_VOICES)
