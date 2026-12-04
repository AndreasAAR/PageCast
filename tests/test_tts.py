"""Tests for TTS engine registry and adapters."""

from pathlib import Path

import pytest

from pagecast.exceptions import TTSError
from pagecast.tts import create_engine
from pagecast.tts.edge import _speed_to_edge_rate


def test_edge_rate_conversion() -> None:
    assert _speed_to_edge_rate(1.0) == "+0%"
    assert _speed_to_edge_rate(1.25) == "+25%"
    assert _speed_to_edge_rate(0.8) == "-20%"


def test_unknown_engine_raises() -> None:
    with pytest.raises(TTSError):
        create_engine("nonexistent")


@pytest.mark.asyncio
async def test_mock_engine_synthesizes_valid_wav(tmp_path: Path) -> None:
    engine = create_engine("mock")
    voices = await engine.list_voices()
    assert len(voices) >= 1

    out = tmp_path / "sample.wav"
    result = await engine.synthesize_to_file("Hello world from PageCast.", out)
    assert result == out
    assert out.exists() and out.stat().st_size > 100
