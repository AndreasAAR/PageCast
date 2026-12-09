"""Typer + Rich CLI for PageCast."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Literal

import typer
from rich.console import Console
from rich.panel import Panel
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

from pagecast.demo import create_public_domain_demo_epub
from pagecast.exceptions import PageCastError
from pagecast.ingestion import ingest_book
from pagecast.ingestion.cleaner import load_glossary, parse_chapter_selection
from pagecast.models import ConversionConfig, ProgressEvent
from pagecast.pipeline import AudiobookConverter
from pagecast.tts import AVAILABLE_ENGINES, create_engine

LEGAL_NOTICE = (
    "Legal Notice: PageCast is strictly for public-domain works, open-access texts, "
    "personal notes, and books you hold the legal rights to convert. "
    "Do not use with unauthorized copyrighted material."
)

app = typer.Typer(
    name="pagecast",
    help=f"Convert public-domain & user-owned EPUB/PDF books into M4B/MP3 audiobooks.\n\n{LEGAL_NOTICE}",
    no_args_is_help=True,
)
console = Console()


@app.command()
def inspect(
    book_path: Path = typer.Argument(..., exists=True, readable=True, help="Path to EPUB or PDF file."),
) -> None:
    """Inspect a book's metadata, detected chapters, word counts, and estimated listening time."""
    try:
        book = ingest_book(book_path)
    except PageCastError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    console.print(
        Panel.fit(
            f"[bold]{book.title}[/bold]\n"
            f"Author: {book.author}\n"
            f"Chapters: {len(book.chapters)} | Words: {book.total_words:,} | "
            f"Est. duration: ~{book.estimated_minutes:.1f} min | "
            f"Cover art: {'Yes' if book.cover_bytes else 'No'}",
            title="Book Summary",
            border_style="cyan",
        )
    )

    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("#", justify="right", width=4)
    table.add_column("Chapter Title")
    table.add_column("Words", justify="right")
    table.add_column("Est. Min", justify="right")
    table.add_column("Preview", max_width=50)

    for ch in book.chapters:
        preview = ch.text[:60].replace("\n", " ") + ("..." if len(ch.text) > 60 else "")
        table.add_row(str(ch.index), ch.title, f"{ch.word_count:,}", f"{ch.estimated_minutes:.1f}", preview)

    console.print(table)


@app.command()
def voices(
    engine: str = typer.Option(
        "edge", "--engine", "-e", help=f"TTS engine ({', '.join(sorted(AVAILABLE_ENGINES))})."
    ),
    lang: str | None = typer.Option(None, "--lang", "-l", help="Filter by language prefix (e.g. en-US)."),
    limit: int = typer.Option(30, "--limit", help="Maximum number of voices to display."),
) -> None:
    """List available voices for a TTS engine."""
    try:
        tts = create_engine(engine)
        voice_list = asyncio.run(tts.list_voices(language_prefix=lang))
    except PageCastError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    table = Table(title=f"Voices for '{engine}' ({len(voice_list)} total)", show_header=True)
    table.add_column("Voice ID", style="cyan")
    table.add_column("Language")
    table.add_column("Gender")
    table.add_column("Name")

    for v in voice_list[:limit]:
        table.add_row(v.id, v.language, v.gender, v.name)

    console.print(table)


@app.command()
def convert(
    book_path: Path = typer.Argument(..., exists=True, readable=True, help="Path to EPUB or PDF file."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Output .m4b or .mp3 path."),
    engine: str = typer.Option("edge", "--engine", "-e", help="TTS engine: edge, kokoro, openai, mock."),
    voice: str | None = typer.Option(
        None, "--voice", "-v", help="Voice ID (uses engine default if omitted)."
    ),
    speed: float = typer.Option(0.94, "--speed", "-s", min=0.5, max=2.0, help="Narration speed multiplier."),
    fmt: Literal["m4b", "mp3"] = typer.Option("m4b", "--format", "-f", help="Output format: m4b or mp3."),
    chapters: str | None = typer.Option(
        None, "--chapters", "-c", help="1-based chapter selection, e.g. '1-3,5' (default: all)."
    ),
    cache_dir: Path | None = typer.Option(None, "--cache-dir", help="Directory for resumable chunk cache."),
    concurrency: int = typer.Option(3, "--concurrency", min=1, max=10, help="Parallel TTS chunk requests."),
    no_announce: bool = typer.Option(False, "--no-announce", help="Do not read chapter titles aloud."),
    paragraph_pause: int = typer.Option(
        650, "--paragraph-pause", min=0, max=3000, help="Pause between paragraphs in milliseconds."
    ),
    chapter_pause: int = typer.Option(
        2200, "--chapter-pause", min=0, max=5000, help="Pause between chapters in milliseconds."
    ),
    pause_jitter: float = typer.Option(
        0.15, "--pause-jitter", min=0.0, max=0.4, help="Organic ±jitter ratio on pause lengths (0 = fixed)."
    ),
    no_normalize: bool = typer.Option(
        False, "--no-normalize", help="Disable EBU R128 broadcast loudness normalization (-16 LUFS)."
    ),
    no_warm_mastering: bool = typer.Option(
        False, "--no-warm-mastering", help="Disable warm studio EQ, de-essing, and light compression."
    ),
    ambience: Literal["none", "room", "rain"] = typer.Option(
        "rain",
        "--ambience",
        "-a",
        help="Background ambience bed: 'rain' (cozy rain), 'room' (subtle studio floor), or 'none'.",
    ),
    glossary: Path | None = typer.Option(
        None, "--glossary", "-g", exists=True, readable=True, help="TOML pronunciation glossary file."
    ),
    keep_code: bool = typer.Option(
        False,
        "--keep-code",
        help="Read code blocks aloud instead of replacing them with 'Code example omitted.'",
    ),
    llm_clean: bool = typer.Option(
        False,
        "--llm-clean",
        help="Selectively rewrite detected math formulas/equations into spoken English via a lightweight LLM.",
    ),
    llm_model: str | None = typer.Option(
        None, "--llm-model", help="LLM model for --llm-clean (default: qwen2.5:3b on Ollama or gpt-4o-mini)."
    ),
    llm_base_url: str | None = typer.Option(
        None, "--llm-base-url", help="OpenAI-compatible base URL (default: http://localhost:11434/v1)."
    ),
) -> None:
    """Convert an EPUB or PDF book into a chapter-marked M4B or MP3 audiobook."""
    console.print(f"[dim]{LEGAL_NOTICE}[/dim]\n")

    out_path = output or Path("output") / f"{book_path.stem}.{fmt}"

    chapter_indices: list[int] | None = None
    if chapters:
        try:
            book_preview = ingest_book(book_path)
            chapter_indices = parse_chapter_selection(chapters, len(book_preview.chapters))
        except (PageCastError, ValueError) as exc:
            console.print(f"[red]Error:[/red] {exc}")
            raise typer.Exit(code=1) from exc

    glossary_map: dict[str, str] = {}
    if glossary is not None:
        try:
            glossary_map = load_glossary(glossary)
        except Exception as exc:
            console.print(f"[red]Error loading glossary:[/red] {exc}")
            raise typer.Exit(code=1) from exc

    cfg = ConversionConfig(
        engine=engine,
        voice=voice,
        speed=speed,
        output_format=fmt,
        chapter_indices=chapter_indices,
        cache_dir=cache_dir,
        max_concurrency=concurrency,
        announce_chapters=not no_announce,
        paragraph_pause_ms=paragraph_pause,
        chapter_pause_ms=chapter_pause,
        pause_jitter=pause_jitter,
        normalize_audio=not no_normalize,
        warm_mastering=not no_warm_mastering,
        ambience=ambience,
        skip_code=not keep_code,
        glossary=glossary_map,
        llm_clean=llm_clean,
        llm_model=llm_model,
        llm_base_url=llm_base_url,
    )

    converter = AudiobookConverter()

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task_id = progress.add_task("Preparing...", total=100)

        def on_progress(event: ProgressEvent) -> None:
            if event.total_steps > 0:
                progress.update(
                    task_id,
                    total=event.total_steps,
                    completed=event.completed_steps,
                    description=event.message,
                )
            else:
                progress.update(task_id, description=event.message)

        try:
            result = asyncio.run(converter.convert(book_path, out_path, cfg, on_progress=on_progress))
        except PageCastError as exc:
            console.print(f"\n[red]Conversion failed:[/red] {exc}")
            raise typer.Exit(code=1) from exc

    mins, secs = divmod(int(result.duration_seconds), 60)
    console.print(
        Panel.fit(
            f"[green bold]Audiobook Created![/green bold]\n"
            f"Title: {result.book_title} — {result.author}\n"
            f"Output: {result.output_path}\n"
            f"Chapters: {result.chapters_converted} | Duration: {mins}m {secs:02d}s\n"
            f"Chunks synthesized: {result.chunks_synthesized} | Cache hits: {result.cache_hits}",
            border_style="green",
        )
    )


@app.command()
def demo(
    output: Path = typer.Option(
        Path("output/time_machine_demo.m4b"), "--output", "-o", help="Output audiobook path."
    ),
    engine: str = typer.Option("edge", "--engine", "-e", help="TTS engine: edge, kokoro, openai, mock."),
    voice: str | None = typer.Option(
        None, "--voice", "-v", help="Voice ID (uses engine default if omitted)."
    ),
    fmt: Literal["m4b", "mp3"] = typer.Option("m4b", "--format", "-f", help="Output format: m4b or mp3."),
    ambience: Literal["none", "room", "rain"] = typer.Option(
        "rain", "--ambience", "-a", help="Background ambience: rain, room, or none."
    ),
) -> None:
    """Run a 1-command public-domain demo using an excerpt from H. G. Wells' *The Time Machine* (1895)."""
    demo_epub = output.parent / ".demo_time_machine.epub"
    create_public_domain_demo_epub(demo_epub)
    console.print("[cyan]Generated public-domain demo EPUB: The Time Machine (1895) by H. G. Wells[/cyan]")

    cfg = ConversionConfig(
        engine=engine,
        voice=voice,
        speed=0.94,
        output_format=fmt,
        paragraph_pause_ms=650,
        title_pause_ms=1400,
        chapter_pause_ms=2200,
        ambience=ambience,
    )
    try:
        result = asyncio.run(AudiobookConverter().convert(demo_epub, output, cfg))
    except PageCastError as exc:
        console.print(f"[red]Demo failed:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    console.print(
        f"[green bold]Demo ready![/green bold] {result.output_path} "
        f"({result.chapters_converted} chapters, {result.duration_seconds:.1f}s)"
    )


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind host."),
    port: int = typer.Option(8000, "--port", "-p", help="Bind port."),
) -> None:
    """Launch the PageCast FastAPI Web UI."""
    import uvicorn

    console.print(f"[cyan]Starting PageCast Web UI at http://{host}:{port}[/cyan]")
    console.print(f"[dim]{LEGAL_NOTICE}[/dim]")
    uvicorn.run("pagecast.web.app:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    app()
