"""Deterministic offline mock TTS engine for CI, unit tests, and local smoke runs."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

from pagecast.models import VoiceInfo


class MockTTSEngine:
    """Generates short, valid WAV sine-wave tones proportional to text length."""

    name = "mock"
    default_voice = "mock-narrator"
    max_chars_per_chunk = 500
    audio_extension = ".wav"

    async def synthesize_to_file(
        self,
        text: str,
        output_path: Path,
        *,
        voice: str | None = None,
        speed: float = 1.0,
    ) -> Path:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        sample_rate = 16000
        # Short deterministic duration (0.2s–0.8s) scaled by text length and speed
        base_duration = min(0.8, max(0.2, len(text) / 600.0))
        duration = max(0.15, base_duration / max(0.5, speed))
        n_frames = int(sample_rate * duration)
        freq = 330.0 if (voice or self.default_voice) == "mock-narrator" else 440.0

        frames = bytearray()
        for i in range(n_frames):
            sample = int(8000 * math.sin(2.0 * math.pi * freq * (i / sample_rate)))
            frames.extend(struct.pack("<h", sample))

        with wave.open(str(output_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(bytes(frames))

        return output_path

    async def list_voices(self, language_prefix: str | None = None) -> list[VoiceInfo]:
        return [
            VoiceInfo(
                id="mock-narrator",
                name="Mock Narrator (Offline Test Tone)",
                language="en-US",
                gender="Neutral",
                engine=self.name,
            ),
            VoiceInfo(
                id="mock-alt",
                name="Mock Alt Voice (Offline Test Tone)",
                language="en-US",
                gender="Neutral",
                engine=self.name,
            ),
        ]
