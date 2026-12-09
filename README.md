# PageCast

**Transform public-domain and user-owned EPUB & PDF books into chapter-marked `.m4b` and `.mp3` audiobooks using pluggable neural Text-to-Speech engines.**

> **Legal & Copyright Disclaimer**
>
> PageCast is designed strictly for **public-domain works** (such as books from [Project Gutenberg](https://www.gutenberg.org/) or [Standard Ebooks](https://standardebooks.org/)), **open-access papers**, **personal notes**, and **documents to which you hold the legal rights**.
> **Do not use PageCast to convert, reproduce, or distribute copyrighted material without authorization from the rights holder.** Users are solely responsible for ensuring their use complies with applicable copyright laws.

---

## Why PageCast?

Most hobby PDF/EPUB-to-audio scripts dump raw text into a single TTS call and output a flat `.mp3` file. PageCast is architected as a production-style media pipeline:

- **Layout-Aware Document Ingestion**
  - **EPUB**: Spine-ordered XHTML extraction via `ebooklib` + `BeautifulSoup`, preserving chapter hierarchy, author/title metadata, and embedded cover art while stripping navigation/TOC boilerplate.
  - **PDF**: Layout-aware extraction via `PyMuPDF` (`fitz`) with automatic running header/footer removal, line-break de-hyphenation, and bookmark/TOC-driven chapter segmentation.
- **Hybrid Speech-Friendly Cleanup & Smart Chunking**
  - **Deterministic stage (always on)**: Shortens long URLs (`https://www.docs.python.org/3/library/re.html` → `docs.python.org`), strips inline citation/footnote brackets (`[1]`, `[12–15]`) and ASCII dividers (`---`, `***`), normalizes ligatures/punctuation, and splits on sentence boundaries.
  - **Selective LLM stage (opt-in `--llm-clean`)**: Detects math formulas/equations (`$E = mc^2$`, `\frac{a}{b}`, `∑`, `∫`) and escalates **only** those paragraphs to a lightweight OpenAI-compatible model (local **Ollama** like `qwen2.5:3b` or cloud APIs) with SHA-256 caching — leaving normal prose 100% verbatim.
- **Pluggable TTS Architecture (Adapter Pattern)**
  - `edge` (**Edge-TTS**): Free, high-quality Microsoft neural voices out of the box.
  - `kokoro` (**Kokoro-ONNX**): Fast, local CPU-friendly neural TTS (100% offline, zero API cost; optional extra).
  - `openai` (**OpenAI TTS**): Commercial API adapter (`tts-1` / `tts-1-hd` / `gpt-4o-mini-tts`; optional extra).
  - `mock`: Deterministic synthetic tone generator for fast, offline CI testing.
- **True `.m4b` Audiobook Packaging & Cozy Mastering**
  - Concatenates chapter audio via `ffmpeg` (automatically falling back to `imageio-ffmpeg` if system `ffmpeg` is not installed), writes standard `FFMETADATA1` chapter markers, embeds title/author tags, and attaches book cover art.
  - Applies warm studio EQ (low-mid warmth + gentle 6.5 kHz de-essing + light compression), EBU R128 `-16 LUFS` loudness normalization, smart dialogue/scene-break pacing with deterministic `±15%` organic pause jitter, and optional procedural ambience (`room` studio floor or `rain` evening bed).
- **Resumable Chunk Caching**
  - Caches synthesized chunks by content hash (`sha256` of engine + voice + speed + text), so interrupted long-book conversions resume cleanly without re-synthesizing completed chapters.
- **CLI + Web UI**
  - **Typer + Rich CLI** for scripting and terminal workflows.
  - **FastAPI + Single-Page Web UI** with drag-and-drop upload, chapter preview & selection, voice picker, live conversion progress, and an in-browser audio player.

---

## Architecture

```text
EPUB / PDF ──▶ Ingestion (epub.py / pdf.py) ──▶ Cleaner & Chunker
                                                        │
                                                        ▼
               CLI (cli.py) / Web UI (web/app.py) ──▶ Pipeline (converter.py)
                                                        │  ├── Hash-based chunk cache
                                                        │  └── TTSEngine (edge | kokoro | openai | mock)
                                                        ▼
                                                 Audio Builder (ffmpeg)
                                                        │
                                                        ▼
                                    Chapter-marked .m4b (with cover) or .mp3
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/DECISIONS.md](docs/DECISIONS.md) for full engineering details.

---

## Quickstart

### 1. Install with `uv` (recommended)

```bash
# Core install (includes EPUB/PDF parsing, Edge-TTS, bundled ffmpeg, CLI, Web UI)
uv sync

# Optional: add local offline neural TTS (Kokoro-ONNX)
uv sync --extra kokoro

# Optional: add OpenAI TTS support
uv sync --extra openai

# Development & test tools
uv sync --extra dev
```

### 2. Try a 1-command public-domain demo

```bash
# Generates a chapter-marked M4B from a public-domain excerpt of H. G. Wells' The Time Machine (1895)
uv run pagecast demo
```

### 3. Inspect a book's chapters

```bash
uv run pagecast inspect path/to/book.epub
```

### 3. Convert to a chapter-marked `.m4b` audiobook

```bash
# Using Edge-TTS (free neural voices)
uv run pagecast convert path/to/book.epub -o output/book.m4b --engine edge --voice en-US-AndrewMultilingualNeural

# Convert only specific chapters (1-based) to test quickly
uv run pagecast convert path/to/book.pdf -o output/sample.m4b --chapters 1-2

# Export as MP3 instead of M4B
uv run pagecast convert path/to/book.epub -o output/book.mp3 --format mp3

# Enable selective LLM formula verbalization (uses local Ollama qwen2.5:3b by default)
uv run pagecast convert path/to/textbook.pdf -o output/textbook.m4b --llm-clean
```

### 4. Launch the Web UI

```bash
uv run pagecast serve --port 8000
```

Then open `http://127.0.0.1:8000` in your browser.

---

## Optional TTS Backend Setup

### Kokoro-ONNX (Local, Offline Neural TTS)
1. Install the extra: `uv sync --extra kokoro`
2. Download the Kokoro ONNX model (`kokoro-v1.0.onnx`) and voices (`voices-v1.0.bin`) from the official `kokoro-onnx` releases into `./models/` (or set `PAGECAST_KOKORO_MODEL` and `PAGECAST_KOKORO_VOICES`).
3. Run with `--engine kokoro --voice af_heart`.

### OpenAI TTS
1. Install the extra: `uv sync --extra openai`
2. Set `OPENAI_API_KEY` in your environment.
3. Run with `--engine openai --voice alloy`.

---

## Development & Testing

```bash
# Run the full test suite (runs completely offline using MockTTSEngine + real ffmpeg muxing)
uv run pytest

# Lint & format check
uv run ruff check src tests
```

---

## License

MIT — see [LICENSE](LICENSE).
