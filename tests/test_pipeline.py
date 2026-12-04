"""End-to-end pipeline tests covering EPUB/PDF conversion and chunk cache resumability."""

from pathlib import Path

import pytest

from pagecast.demo import create_public_domain_demo_epub
from pagecast.models import ConversionConfig, ProgressEvent
from pagecast.pipeline import AudiobookConverter


@pytest.mark.asyncio
async def test_pipeline_epub_to_m4b_and_cache_reuse(sample_epub: Path, tmp_path: Path) -> None:
    cache_dir = tmp_path / "cache"
    out_m4b = tmp_path / "starlight.m4b"
    events: list[ProgressEvent] = []

    cfg = ConversionConfig(
        engine="mock",
        output_format="m4b",
        cache_dir=cache_dir,
    )
    converter = AudiobookConverter()

    first = await converter.convert(sample_epub, out_m4b, cfg, on_progress=events.append)
    assert first.output_path.exists()
    assert first.chapters_converted == 2
    assert first.chunks_synthesized >= 2
    assert first.cache_hits == 0
    assert any(e.stage == "done" for e in events)

    # Second run with same settings should hit cache for every chunk
    out_m4b_2 = tmp_path / "starlight_cached.m4b"
    second = await converter.convert(sample_epub, out_m4b_2, cfg)
    assert second.output_path.exists()
    assert second.chunks_synthesized == 0
    assert second.cache_hits == first.chunks_synthesized


@pytest.mark.asyncio
async def test_pipeline_pdf_chapter_subset(sample_pdf: Path, tmp_path: Path) -> None:
    out_mp3 = tmp_path / "nav_ch1.mp3"
    cfg = ConversionConfig(
        engine="mock",
        output_format="mp3",
        chapter_indices=[1],
        cache_dir=tmp_path / "cache",
    )
    result = await AudiobookConverter().convert(sample_pdf, out_mp3, cfg)
    assert result.output_path.exists()
    assert result.chapters_converted == 1
    assert result.duration_seconds > 0


@pytest.mark.asyncio
async def test_public_domain_demo_epub_converts(tmp_path: Path) -> None:
    demo_epub = create_public_domain_demo_epub(tmp_path / "demo.epub")
    out_m4b = tmp_path / "demo.m4b"
    cfg = ConversionConfig(engine="mock", output_format="m4b", cache_dir=tmp_path / "cache")
    result = await AudiobookConverter().convert(demo_epub, out_m4b, cfg)
    assert result.output_path.exists()
    assert result.chapters_converted == 2
    assert "Time Machine" in result.book_title
