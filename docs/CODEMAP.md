# PageCast Code Map

## Directory Structure
- `src/pagecast/models.py` — Domain models (`Book`, `Chapter`, `VoiceInfo`, `ConversionConfig`, `ProgressEvent`, `ConversionResult`).
- `src/pagecast/exceptions.py` — Custom exception hierarchy (`PageCastError`, `IngestionError`, `TTSError`, `AudioBuildError`).
- `src/pagecast/ingestion/`
  - `base.py` — `BookParser` protocol.
  - `epub.py` — `EpubParser` (spine parsing, HTML cleaning, cover extraction).
  - `pdf.py` — `PdfParser` (PyMuPDF extraction, repeated header/footer filtering, TOC-based chapters).
  - `cleaner.py` — `clean_text()`, `shorten_url_for_speech()`, `contains_math_or_formula()`, `apply_glossary()`, `plan_chapter_segments()` (dialogue/scene-break pacing + jitter), `chunk_text()`, `parse_chapter_selection()`.
  - `llm_cleaner.py` — `SelectiveLLMCleaner`, `OpenAICompatibleRewriter` (Ollama/OpenAI), `MockRewriter`.
  - `__init__.py` — `ingest_book()` format router.
- `src/pagecast/tts/`
  - `base.py` — `TTSEngine` protocol.
  - `edge.py` — `EdgeTTSEngine`.
  - `kokoro.py` — `KokoroTTSEngine` (local ONNX, lazy import).
  - `openai_tts.py` — `OpenAITTSEngine` (lazy import).
  - `mock.py` — `MockTTSEngine` (offline WAV generator for tests).
  - `__init__.py` — `create_engine()`, `AVAILABLE_ENGINES`.
- `src/pagecast/audio/`
  - `ffmpeg_util.py` — `get_ffmpeg_path()`, `probe_duration_seconds()`.
  - `builder.py` — `build_audiobook()`, `concat_audio_files()`, `generate_ffmetadata()`.
- `src/pagecast/pipeline/`
  - `converter.py` — `AudiobookConverter` (end-to-end async pipeline + chunk caching).
- `src/pagecast/cli.py` — Typer CLI (`inspect`, `voices`, `convert`, `demo`, `serve`).
- `src/pagecast/demo.py` — Bundled public-domain EPUB generator (*The Time Machine*, 1895) for 1-command demos.
- `examples/pronunciations.toml` — Example TOML pronunciation glossary for `--glossary`.
- `.github/workflows/ci.yml` — GitHub Actions CI running `ruff` and offline `pytest` across Python 3.11 & 3.12.
- `src/pagecast/web/`
  - `app.py` — FastAPI app, job manager, REST endpoints (`/api/inspect`, `/api/voices`, `/api/jobs`, `/api/jobs/{id}`, `/api/jobs/{id}/download`).
  - `static/index.html` — Single-page Web UI with copyright acknowledgement, chapter selector, progress bar, and audio player.

## Test-to-Implementation Map
| Implementation | Test File |
|---|---|
| `ingestion/cleaner.py` | `tests/test_cleaner.py` |
| `ingestion/llm_cleaner.py` | `tests/test_llm_cleaner.py` |
| `ingestion/epub.py`, `ingestion/pdf.py`, `ingestion/__init__.py` | `tests/test_ingestion.py` |
| `tts/*` | `tests/test_tts.py` |
| `audio/ffmpeg_util.py`, `audio/builder.py` | `tests/test_audio_builder.py` |
| `pipeline/converter.py` | `tests/test_pipeline.py` |
| `web/app.py` | `tests/test_web.py` |
