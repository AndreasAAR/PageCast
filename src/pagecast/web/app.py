"""FastAPI backend for uploading books, previewing chapters, running conversions, and streaming audio."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from pagecast.exceptions import PageCastError
from pagecast.ingestion import SUPPORTED_EXTENSIONS, ingest_book
from pagecast.ingestion.cleaner import parse_chapter_selection
from pagecast.models import ConversionConfig, ProgressEvent
from pagecast.pipeline import AudiobookConverter
from pagecast.tts import AVAILABLE_ENGINES, create_engine

STATIC_DIR = Path(__file__).parent / "static"


@dataclass
class JobState:
    job_id: str
    filename: str
    status: Literal["queued", "ingesting", "synthesizing", "building", "done", "error"] = "queued"
    message: str = "Queued..."
    percent: float = 0.0
    current_chapter: str = ""
    output_path: Path | None = None
    output_format: Literal["m4b", "mp3"] = "m4b"
    book_title: str = ""
    author: str = ""
    duration_seconds: float = 0.0
    chapters_converted: int = 0
    error: str | None = None


@dataclass
class AppWorkspace:
    base_dir: Path
    uploads: dict[str, Path] = field(default_factory=dict)
    jobs: dict[str, JobState] = field(default_factory=dict)

    @property
    def upload_dir(self) -> Path:
        p = self.base_dir / "uploads"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def output_dir(self) -> Path:
        p = self.base_dir / "outputs"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def cache_dir(self) -> Path:
        p = self.base_dir / "cache"
        p.mkdir(parents=True, exist_ok=True)
        return p


class JobCreateRequest(BaseModel):
    upload_id: str
    engine: str = "edge"
    voice: str | None = None
    speed: float = 0.94
    output_format: Literal["m4b", "mp3"] = "m4b"
    chapters: str | None = None
    announce_chapters: bool = True
    paragraph_pause_ms: int = 650
    title_pause_ms: int = 1400
    scene_break_pause_ms: int = 2000
    chapter_pause_ms: int = 2200
    pause_jitter: float = 0.15
    normalize_audio: bool = True
    warm_mastering: bool = True
    ambience: Literal["none", "room", "rain"] = "rain"
    skip_code: bool = True
    llm_clean: bool = False
    llm_model: str | None = None
    llm_base_url: str | None = None
    copyright_confirmed: bool = False


def create_app(workspace_dir: Path | None = None) -> FastAPI:
    api = FastAPI(
        title="PageCast",
        description="Convert public-domain & user-owned EPUB/PDF books into M4B/MP3 audiobooks.",
        version="0.1.0",
    )
    ws = AppWorkspace(base_dir=workspace_dir or (Path.cwd() / ".pagecast_web"))
    api.state.workspace = ws

    @api.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        html_path = STATIC_DIR / "index.html"
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @api.get("/api/health")
    async def health() -> dict[str, object]:
        return {"status": "ok", "engines": sorted(AVAILABLE_ENGINES)}

    @api.get("/api/voices")
    async def list_voices(engine: str = "edge", lang: str | None = "en") -> dict[str, object]:
        try:
            tts = create_engine(engine)
            voices = await tts.list_voices(language_prefix=lang or None)
        except PageCastError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return {
            "engine": engine,
            "default_voice": tts.default_voice,
            "voices": [
                {
                    "id": v.id,
                    "name": v.name,
                    "language": v.language,
                    "gender": v.gender,
                }
                for v in voices[:80]
            ],
        }

    @api.post("/api/inspect")
    async def inspect_upload(file: UploadFile = File(...)) -> dict[str, object]:
        filename = Path(file.filename or "book.epub").name
        ext = Path(filename).suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file type '{ext}'. Upload an EPUB or PDF.",
            )

        upload_id = uuid.uuid4().hex[:12]
        saved_path = ws.upload_dir / f"{upload_id}_{filename}"
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        saved_path.write_bytes(content)

        try:
            book = await asyncio.to_thread(ingest_book, saved_path)
        except PageCastError as exc:
            saved_path.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        ws.uploads[upload_id] = saved_path
        return {
            "upload_id": upload_id,
            "filename": filename,
            "title": book.title,
            "author": book.author,
            "total_words": book.total_words,
            "estimated_minutes": book.estimated_minutes,
            "has_cover": book.cover_bytes is not None,
            "chapters": [
                {
                    "index": ch.index,
                    "title": ch.title,
                    "word_count": ch.word_count,
                    "estimated_minutes": ch.estimated_minutes,
                    "preview": ch.text[:160],
                }
                for ch in book.chapters
            ],
        }

    async def _run_job(job: JobState, src_path: Path, req: JobCreateRequest) -> None:
        converter = AudiobookConverter()
        out_name = f"{src_path.stem}_{job.job_id}.{req.output_format}"
        out_path = ws.output_dir / out_name

        chapter_indices: list[int] | None = None
        try:
            if req.chapters:
                preview = await asyncio.to_thread(ingest_book, src_path)
                chapter_indices = parse_chapter_selection(req.chapters, len(preview.chapters))

            cfg = ConversionConfig(
                engine=req.engine,
                voice=req.voice or None,
                speed=req.speed,
                output_format=req.output_format,
                chapter_indices=chapter_indices,
                cache_dir=ws.cache_dir,
                announce_chapters=req.announce_chapters,
                paragraph_pause_ms=req.paragraph_pause_ms,
                title_pause_ms=req.title_pause_ms,
                scene_break_pause_ms=req.scene_break_pause_ms,
                chapter_pause_ms=req.chapter_pause_ms,
                pause_jitter=req.pause_jitter,
                normalize_audio=req.normalize_audio,
                warm_mastering=req.warm_mastering,
                ambience=req.ambience,
                skip_code=req.skip_code,
                llm_clean=req.llm_clean,
                llm_model=req.llm_model or None,
                llm_base_url=req.llm_base_url or None,
            )

            def on_progress(event: ProgressEvent) -> None:
                job.status = event.stage
                job.message = event.message
                job.percent = event.percent
                job.current_chapter = event.current_chapter

            result = await converter.convert(src_path, out_path, cfg, on_progress=on_progress)
            job.status = "done"
            job.percent = 100.0
            job.message = "Audiobook ready!"
            job.output_path = result.output_path
            job.book_title = result.book_title
            job.author = result.author
            job.duration_seconds = result.duration_seconds
            job.chapters_converted = result.chapters_converted
        except Exception as exc:
            job.status = "error"
            job.error = str(exc)
            job.message = f"Failed: {exc}"

    @api.post("/api/jobs")
    async def start_job(req: JobCreateRequest, background_tasks: BackgroundTasks) -> dict[str, object]:
        if not req.copyright_confirmed:
            raise HTTPException(
                status_code=400,
                detail="Please confirm this material is public-domain or that you hold rights to convert it.",
            )

        src_path = ws.uploads.get(req.upload_id)
        if src_path is None or not src_path.exists():
            raise HTTPException(status_code=404, detail="Upload not found. Please upload the book again.")

        job_id = uuid.uuid4().hex[:12]
        job = JobState(
            job_id=job_id,
            filename=src_path.name,
            output_format=req.output_format,
        )
        ws.jobs[job_id] = job
        background_tasks.add_task(_run_job, job, src_path, req)
        return {"job_id": job_id, "status": job.status}

    @api.get("/api/jobs/{job_id}")
    async def get_job(job_id: str) -> dict[str, object]:
        job = ws.jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found.")
        return {
            "job_id": job.job_id,
            "status": job.status,
            "message": job.message,
            "percent": job.percent,
            "current_chapter": job.current_chapter,
            "book_title": job.book_title,
            "author": job.author,
            "duration_seconds": round(job.duration_seconds, 1),
            "chapters_converted": job.chapters_converted,
            "output_format": job.output_format,
            "download_url": f"/api/jobs/{job.job_id}/download" if job.output_path else None,
            "error": job.error,
        }

    @api.get("/api/jobs/{job_id}/download")
    async def download_job(job_id: str) -> FileResponse:
        job = ws.jobs.get(job_id)
        if job is None or job.output_path is None or not job.output_path.exists():
            raise HTTPException(status_code=404, detail="Audiobook file not ready or not found.")

        media_type = "audio/mp4" if job.output_format == "m4b" else "audio/mpeg"
        safe_title = "".join(c for c in (job.book_title or "audiobook") if c.isalnum() or c in " -_").strip()
        download_name = f"{safe_title or 'audiobook'}.{job.output_format}"
        return FileResponse(path=job.output_path, media_type=media_type, filename=download_name)

    return api


app = create_app()
