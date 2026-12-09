"""Resumable, hash-cached audiobook conversion pipeline."""

from __future__ import annotations

import asyncio
import hashlib
import tempfile
from collections.abc import Callable
from pathlib import Path

from pagecast.audio.builder import ChapterAudio, build_audiobook, concat_audio_files
from pagecast.audio.ffmpeg_util import probe_duration_seconds
from pagecast.exceptions import IngestionError
from pagecast.ingestion import (
    OpenAICompatibleRewriter,
    SelectiveLLMCleaner,
    TextRewriter,
    ingest_book,
)
from pagecast.ingestion.cleaner import (
    apply_glossary,
    normalize_heading_for_speech,
    plan_chapter_segments,
)
from pagecast.models import Book, Chapter, ConversionConfig, ConversionResult, ProgressEvent
from pagecast.tts import TTSEngine, create_engine

ProgressCallback = Callable[[ProgressEvent], None]


def _chunk_cache_key(engine_name: str, voice: str, speed: float, text: str) -> str:
    payload = f"{engine_name}|{voice}|{speed:.2f}|{text}".encode()
    return hashlib.sha256(payload).hexdigest()


class AudiobookConverter:
    """Orchestrates ingestion, chunked TTS synthesis with caching, and M4B/MP3 assembly."""

    def __init__(
        self,
        engine: TTSEngine | None = None,
        rewriter: TextRewriter | None = None,
    ) -> None:
        self._injected_engine = engine
        self._injected_rewriter = rewriter

    async def convert(
        self,
        input_path: str | Path,
        output_path: str | Path,
        config: ConversionConfig | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> ConversionResult:
        cfg = config or ConversionConfig()
        src = Path(input_path)
        dst = Path(output_path)

        def emit(event: ProgressEvent) -> None:
            if on_progress is not None:
                on_progress(event)

        emit(ProgressEvent(stage="ingesting", message=f"Parsing {src.name}..."))
        book: Book = await asyncio.to_thread(ingest_book, src, skip_code=cfg.skip_code)

        # Filter chapters if a subset was requested
        chapters: list[Chapter] = book.chapters
        if cfg.chapter_indices is not None:
            wanted = set(cfg.chapter_indices)
            chapters = [ch for ch in book.chapters if ch.index in wanted]
            if not chapters:
                raise IngestionError("No chapters matched the requested chapter indices.")

        engine = self._injected_engine or create_engine(cfg.engine, **cfg.extra_engine_options)
        voice = cfg.voice or engine.default_voice

        cache_dir = cfg.cache_dir or (dst.parent / ".pagecast_cache")
        cache_dir.mkdir(parents=True, exist_ok=True)

        # Optional Stage-2 selective LLM cleanup for formula/math-heavy paragraphs only
        llm_cleaner: SelectiveLLMCleaner | None = None
        if cfg.llm_clean or self._injected_rewriter is not None:
            rewriter = self._injected_rewriter or OpenAICompatibleRewriter(
                model=cfg.llm_model,
                base_url=cfg.llm_base_url,
                api_key=cfg.llm_api_key,
            )
            llm_cleaner = SelectiveLLMCleaner(rewriter=rewriter, cache_dir=cache_dir)

        # Prepare context-aware segments and organic per-gap pauses across all selected chapters
        # Each entry: (Chapter, list_of_text_segments, list_of_per_gap_pauses_ms)
        chapter_chunks: list[tuple[Chapter, list[str], list[int]]] = []
        total_chunks = 0
        for ch in chapters:
            chapter_text = (
                await llm_cleaner.clean_chapter_text(ch.text) if llm_cleaner is not None else ch.text
            )
            if cfg.glossary:
                chapter_text = apply_glossary(chapter_text, cfg.glossary)
            body_segments, body_pauses = plan_chapter_segments(
                chapter_text,
                max_chars=engine.max_chars_per_chunk,
                paragraph_pause_ms=cfg.paragraph_pause_ms,
                scene_break_pause_ms=cfg.scene_break_pause_ms,
                pause_jitter=cfg.pause_jitter,
                seed_key=f"{ch.index}:{ch.title}",
            )
            if not body_segments:
                continue

            segments: list[str] = []
            pauses: list[int] = []
            if cfg.announce_chapters and not chapter_text.lower().startswith(ch.title.lower()):
                spoken_title = normalize_heading_for_speech(ch.title)
                if spoken_title:
                    segments.append(spoken_title)
                    pauses.append(cfg.title_pause_ms)

            segments.extend(body_segments)
            pauses.extend(body_pauses)
            chapter_chunks.append((ch, segments, pauses))
            total_chunks += len(segments)

        if total_chunks == 0:
            raise IngestionError("Selected chapters produced 0 chunks of text.")

        sem = asyncio.Semaphore(max(1, cfg.max_concurrency))
        completed_chunks = 0
        cache_hits = 0
        synthesized_count = 0

        async def synthesize_one(chapter_title: str, text: str) -> Path:
            nonlocal completed_chunks, cache_hits, synthesized_count
            digest = _chunk_cache_key(engine.name, voice, cfg.speed, text)
            cached_path = cache_dir / f"{digest}{engine.audio_extension}"

            if cached_path.exists() and cached_path.stat().st_size > 0:
                cache_hits += 1
            else:
                async with sem:
                    tmp_target = cache_dir / f".tmp_{digest}{engine.audio_extension}"
                    await engine.synthesize_to_file(
                        text,
                        tmp_target,
                        voice=voice,
                        speed=cfg.speed,
                    )
                    tmp_target.replace(cached_path)
                    synthesized_count += 1

            completed_chunks += 1
            emit(
                ProgressEvent(
                    stage="synthesizing",
                    message=f"Synthesizing {chapter_title} ({completed_chunks}/{total_chunks})",
                    completed_steps=completed_chunks,
                    total_steps=total_chunks,
                    current_chapter=chapter_title,
                )
            )
            return cached_path

        # Synthesize chapters while preserving exact chunk order
        with tempfile.TemporaryDirectory(prefix="pagecast_chapters_") as tmp_chap_dir:
            chap_dir = Path(tmp_chap_dir)
            assembled_chapters: list[ChapterAudio] = []

            for ch_idx, (ch, chunks, pauses) in enumerate(chapter_chunks):
                tasks = [synthesize_one(ch.title, chunk) for chunk in chunks]
                chunk_paths = await asyncio.gather(*tasks)

                is_last_chapter = ch_idx == len(chapter_chunks) - 1
                chapter_wav = chap_dir / f"chapter_{ch.index:04d}.wav"
                await asyncio.to_thread(
                    concat_audio_files,
                    list(chunk_paths),
                    chapter_wav,
                    pauses_ms=pauses,
                    trailing_pause_ms=0 if is_last_chapter else cfg.chapter_pause_ms,
                )
                duration = await asyncio.to_thread(probe_duration_seconds, chapter_wav)
                assembled_chapters.append(
                    ChapterAudio(
                        index=ch.index,
                        title=ch.title,
                        audio_path=chapter_wav,
                        duration_seconds=duration,
                    )
                )

            emit(
                ProgressEvent(
                    stage="building",
                    message=f"Mastering & packaging {len(assembled_chapters)} chapters into {dst.name}...",
                    completed_steps=total_chunks,
                    total_steps=total_chunks,
                )
            )

            out_path, total_duration = await asyncio.to_thread(
                build_audiobook,
                chapters=assembled_chapters,
                output_path=dst,
                title=book.title,
                author=book.author,
                output_format=cfg.output_format,
                cover_bytes=book.cover_bytes,
                cover_ext=book.cover_ext,
                normalize_audio=cfg.normalize_audio,
                warm_mastering=cfg.warm_mastering,
                ambience=cfg.ambience,
            )

        emit(
            ProgressEvent(
                stage="done",
                message=f"Audiobook ready: {out_path.name}",
                completed_steps=total_chunks,
                total_steps=total_chunks,
            )
        )

        return ConversionResult(
            output_path=out_path,
            book_title=book.title,
            author=book.author,
            chapters_converted=len(assembled_chapters),
            duration_seconds=total_duration,
            cache_hits=cache_hits,
            chunks_synthesized=synthesized_count,
        )
