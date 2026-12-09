"""Tests for FFMETADATA1 generation and real ffmpeg M4B/MP3 audiobook assembly."""

from pathlib import Path

import pytest

from pagecast.audio import (
    ChapterAudio,
    build_audiobook,
    concat_audio_files,
    generate_ffmetadata,
    generate_silence_wav,
    probe_duration_seconds,
)
from pagecast.tts import MockTTSEngine


def test_generate_ffmetadata_escapes_and_marks_chapters(tmp_path: Path) -> None:
    chapters = [
        ChapterAudio(
            index=1, title="Ch 1: Intro = Start", audio_path=tmp_path / "1.wav", duration_seconds=1.5
        ),
        ChapterAudio(index=2, title="Ch 2; Next", audio_path=tmp_path / "2.wav", duration_seconds=2.0),
    ]
    meta = generate_ffmetadata(title="My Book", author="Jane Doe", chapters=chapters)
    assert ";FFMETADATA1" in meta
    assert "START=0" in meta
    assert "END=1500" in meta
    assert "START=1500" in meta
    assert "END=3500" in meta
    assert r"title=Ch 1: Intro \= Start" in meta


@pytest.mark.asyncio
async def test_build_m4b_and_mp3_with_ffmpeg(tmp_path: Path) -> None:
    engine = MockTTSEngine()
    c1 = await engine.synthesize_to_file("Chapter one text.", tmp_path / "c1.wav")
    c2 = await engine.synthesize_to_file("Chapter two text.", tmp_path / "c2.wav")

    chapters = [
        ChapterAudio(index=1, title="Chapter 1", audio_path=c1, duration_seconds=probe_duration_seconds(c1)),
        ChapterAudio(index=2, title="Chapter 2", audio_path=c2, duration_seconds=probe_duration_seconds(c2)),
    ]

    m4b_out, m4b_dur = build_audiobook(
        chapters=chapters,
        output_path=tmp_path / "book.m4b",
        title="Test Book",
        author="Test Author",
        output_format="m4b",
    )
    assert m4b_out.exists() and m4b_out.stat().st_size > 1000
    assert m4b_dur > 0.2

    mp3_out, mp3_dur = build_audiobook(
        chapters=chapters,
        output_path=tmp_path / "book.mp3",
        title="Test Book",
        author="Test Author",
        output_format="mp3",
        ambience="rain",
    )
    assert mp3_out.exists() and mp3_out.stat().st_size > 1000
    assert mp3_dur > 0.2


@pytest.mark.asyncio
async def test_concat_inserts_calibrated_silence_pauses(tmp_path: Path) -> None:
    engine = MockTTSEngine()
    c1 = await engine.synthesize_to_file("Chapter One", tmp_path / "c1.wav")
    c2 = await engine.synthesize_to_file("Paragraph one text.", tmp_path / "c2.wav")
    c3 = await engine.synthesize_to_file("Paragraph two text.", tmp_path / "c3.wav")

    raw_total = sum(probe_duration_seconds(p) for p in (c1, c2, c3))
    stitched = concat_audio_files(
        [c1, c2, c3],
        tmp_path / "stitched.wav",
        pause_ms=500,
        pause_after_first_ms=1200,
        trailing_pause_ms=800,
    )
    stitched_dur = probe_duration_seconds(stitched)
    # Expected extra silence: 1.2s + 0.5s + 0.8s = 2.5s
    assert stitched_dur >= raw_total + 2.3

    sil = generate_silence_wav(600, tmp_path / "sil.wav")
    assert 0.55 <= probe_duration_seconds(sil) <= 0.65

    # Explicit per-gap pauses_ms (e.g. jittered dialogue/scene-break pauses)
    varied = concat_audio_files(
        [c1, c2, c3],
        tmp_path / "varied.wav",
        pauses_ms=[320, 1450],
    )
    assert probe_duration_seconds(varied) >= raw_total + 1.65
