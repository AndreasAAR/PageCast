"""Tests for the selective LLM formula rewriter (escalation, caching, fallback, pipeline)."""

from pathlib import Path

import pytest

from pagecast.ingestion.llm_cleaner import MockRewriter, SelectiveLLMCleaner
from pagecast.models import ConversionConfig
from pagecast.pipeline import AudiobookConverter


class _FailingRewriter:
    model_id = "failing-model"

    async def rewrite_for_speech(self, paragraph: str) -> str:
        raise RuntimeError("LLM server offline")


@pytest.mark.asyncio
async def test_selective_cleaner_only_escalates_math_and_caches(tmp_path: Path) -> None:
    rewriter = MockRewriter()
    cleaner = SelectiveLLMCleaner(rewriter=rewriter, cache_dir=tmp_path / "cache")

    chapter = (
        "Normal opening paragraph with no equations at all.\n\n"
        "Einstein's famous relation is $E = mc^2$ in physics.\n\n"
        "Another plain narrative paragraph that must stay verbatim."
    )

    cleaned_first = await cleaner.clean_chapter_text(chapter)
    assert "E equals m c squared" in cleaned_first
    assert "Normal opening paragraph with no equations at all." in cleaned_first
    assert len(rewriter.calls) == 1
    assert cleaner.stats.paragraphs_scanned == 3
    assert cleaner.stats.paragraphs_escalated == 1
    assert cleaner.stats.cache_hits == 0

    # Second run hits disk cache and makes 0 new LLM calls
    cleaner2 = SelectiveLLMCleaner(rewriter=rewriter, cache_dir=tmp_path / "cache")
    cleaned_second = await cleaner2.clean_chapter_text(chapter)
    assert cleaned_second == cleaned_first
    assert len(rewriter.calls) == 1
    assert cleaner2.stats.cache_hits == 1


@pytest.mark.asyncio
async def test_selective_cleaner_falls_back_gracefully_on_error() -> None:
    cleaner = SelectiveLLMCleaner(rewriter=_FailingRewriter())
    para = "The sum satisfies ∑ x_i ≈ 10."
    result = await cleaner.clean_chapter_text(para)
    assert result == para
    assert cleaner.stats.fallbacks == 1


@pytest.mark.asyncio
async def test_pipeline_accepts_injected_rewriter(sample_epub: Path, tmp_path: Path) -> None:
    rewriter = MockRewriter()
    cfg = ConversionConfig(
        engine="mock",
        output_format="m4b",
        chapter_indices=[1],
        cache_dir=tmp_path / "cache",
        llm_clean=True,
    )
    result = await AudiobookConverter(rewriter=rewriter).convert(sample_epub, tmp_path / "out.m4b", cfg)
    assert result.output_path.exists()
    # Sample EPUB has plain prose only, so LLM should not have been called at all!
    assert len(rewriter.calls) == 0
