# Architectural Decisions (ADR)

## ADR-001: Pluggable TTS Adapter Pattern with Lazy Optional Extras
- **Context:** Neural TTS backends vary wildly in footprint (Edge-TTS is lightweight, Kokoro-ONNX pulls ONNX Runtime + numpy/soundfile, OpenAI requires SDK + API key).
- **Decision:** Define a minimal async `TTSEngine` protocol and keep `kokoro` and `openai` as optional extras imported lazily inside their adapters.
- **Consequence:** Core install stays fast and portable while showcasing clean dependency inversion and real multi-backend extensibility.

## ADR-002: Bundled `ffmpeg` Fallback via `imageio-ffmpeg`
- **Context:** Producing real chapter-marked `.m4b` files requires `ffmpeg`, which is frequently missing on Windows developer machines.
- **Decision:** Resolve `shutil.which("ffmpeg")` first, then fall back to `imageio_ffmpeg.get_ffmpeg_exe()`.
- **Consequence:** Zero-friction `.m4b` generation on any OS right after `uv sync`, with zero manual PATH configuration.

## ADR-003: Content-Hashed Chunk Caching for Resumability
- **Context:** Full-length books contain hundreds of chunks; network blips or user cancellation shouldn't discard hours of synthesis.
- **Decision:** Hash `(engine, voice, speed, chunk_text)` with SHA-256 and store chunk audio in a cache directory keyed by that digest.
- **Consequence:** Re-running a book skips already-synthesized chunks automatically and invalidates cleanly if voice, speed, or text changes.

## ADR-004: Zero-Build Vanilla Single-Page Web UI Served by FastAPI
- **Context:** Adding a separate Node/Vite build step complicates local portfolio demos for Python reviewers.
- **Decision:** Serve a modern, self-contained HTML/CSS/JS frontend directly from FastAPI (`src/pagecast/web/static/index.html`).
- **Consequence:** One command (`uv run pagecast serve`) launches the complete full-stack experience with zero Node toolchain required.

## ADR-005: Hybrid Deterministic + Selective LLM Text Cleanup
- **Context:** Books often contain speech-unfriendly artifacts (long URLs, bracketed footnotes `[12–15]`, ASCII dividers, and math formulas like `$E = mc^2$` or `\frac{a}{b}`). Sending an entire book through an LLM is slow, costly, and risks altering the author's prose.
- **Decision:** Apply deterministic rules (`cleaner.py`) for URL shortening (bare domain/subdomain only), citation bracket removal, and divider stripping; use a fast heuristic (`contains_math_or_formula()`) to selectively escalate **only** formula-bearing paragraphs to an optional lightweight OpenAI-compatible LLM (`llm_cleaner.py` — local Ollama or cloud API) with SHA-256 caching and graceful fallback.
- **Consequence:** Normal prose is 100% verbatim at zero token cost, URLs/noise are cleaned in <1 ms, and technical books with equations get natural spoken narration without risking full-book hallucinations.
