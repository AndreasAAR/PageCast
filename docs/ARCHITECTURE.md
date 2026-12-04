# PageCast Architecture

## Purpose
PageCast converts public-domain or user-owned EPUB and PDF books into chapter-marked `.m4b` (or `.mp3`) audiobooks through a modular, testable Python pipeline exposed via both a Typer CLI and a FastAPI Web UI.

## Subsystems & Boundaries

1. **Domain Layer (`src/pagecast/models.py`, `exceptions.py`)**
   - Pure Pydantic/dataclass data models (`Book`, `Chapter`, `ConversionConfig`, `ProgressEvent`, `ConversionResult`) and typed exceptions.
   - Zero dependencies on I/O, TTS providers, CLI, or web frameworks.

2. **Ingestion Layer (`src/pagecast/ingestion/`)**
   - Parses `.epub` and `.pdf` files into normalized `Book` / `Chapter` structures.
   - `epub.py`: Reads spine order via `ebooklib`, cleans XHTML with `BeautifulSoup`, extracts cover art and Dublin Core metadata.
   - `pdf.py`: Uses `PyMuPDF` (`fitz`) to detect/strip repeated page headers & footers, de-hyphenate wrapped lines, and split chapters via PDF TOC bookmarks (with page-group fallback).
   - `cleaner.py`: Normalizes unicode/punctuation and splits chapter prose into sentence-aligned chunks respecting per-engine limits.

3. **TTS Layer (`src/pagecast/tts/`)**
   - Defines `TTSEngine` protocol (`synthesize_to_file`, `list_voices`, `max_chars_per_chunk`).
   - Concrete adapters:
     - `edge.py` (`EdgeTTSEngine`): Free Microsoft neural voices via `edge-tts`.
     - `kokoro.py` (`KokoroTTSEngine`): Local ONNX neural TTS via `kokoro-onnx` (lazy import).
     - `openai_tts.py` (`OpenAITTSEngine`): OpenAI Audio Speech API (lazy import).
     - `mock.py` (`MockTTSEngine`): Offline deterministic WAV tone generator for tests.
   - `create_engine()` factory resolves engine names cleanly.

4. **Audio Assembly Layer (`src/pagecast/audio/`)**
   - `ffmpeg_util.py`: Locates system `ffmpeg` or falls back to the static binary bundled by `imageio-ffmpeg`.
   - `builder.py`: Measures chapter durations, concatenates chunk audio per chapter, writes `FFMETADATA1` chapter markers, and muxes into `.m4b` (AAC in MP4 container + optional cover art) or `.mp3`.

5. **Pipeline Orchestration (`src/pagecast/pipeline/converter.py`)**
   - Coordinates: ingest → chapter filtering → text chunking → hash-cached synthesis → chapter stitching → final `.m4b`/`.mp3` build.
   - Emits `ProgressEvent` updates to callbacks (consumed by Rich progress bars in CLI and background job trackers in FastAPI).

6. **Interfaces (`src/pagecast/cli.py`, `src/pagecast/web/`)**
   - `cli.py`: Typer + Rich commands (`inspect`, `voices`, `convert`, `serve`).
   - `web/app.py` + `web/static/index.html`: FastAPI REST API + vanilla HTML/CSS/JS single-page app for uploading books, previewing chapters, running background conversions, polling progress, and streaming/downloading finished audiobooks.

## Permitted Dependency Direction
```text
models / exceptions
       ▲
       ├── ingestion
       ├── tts
       └── audio
             ▲
          pipeline
             ▲
       ┌─────┴─────┐
      cli         web
```
Core modules never import `cli` or `web`.

## Extension Points
- **New input format** (e.g., `.txt`, `.docx`, `.md`): Implement `BookParser` in `src/pagecast/ingestion/` and register the extension in `ingestion/__init__.py`.
- **New TTS backend** (e.g., ElevenLabs, Piper, Chatterbox): Implement `TTSEngine` in `src/pagecast/tts/` and register it in `tts/__init__.py`.

## Build, Lint & Test Commands
```powershell
uv sync --extra dev
uv run pytest
uv run ruff check src tests
```
