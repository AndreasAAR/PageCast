# PageCast — Agent Instructions

## Purpose
PageCast is a Python package, CLI, and FastAPI web application that converts public-domain and user-owned EPUB/PDF books into chapter-marked `.m4b` and `.mp3` audiobooks using pluggable TTS backends.

## Required Reading Before Changes
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Subsystems, boundaries, dependency direction, and execution flows.
- [docs/CODEMAP.md](docs/CODEMAP.md) — Directory layout, key symbols, and test-to-implementation mapping.
- [docs/DECISIONS.md](docs/DECISIONS.md) — Architectural decisions and trade-offs.

## Conventions
- Python 3.11+ with `uv` for environment management.
- Strict layered dependency direction: `models`/`exceptions` ← `ingestion`/`tts`/`audio` ← `pipeline` ← `cli`/`web`.
- Never import `cli` or `web` from core modules (`ingestion`, `tts`, `audio`, `pipeline`).
- Optional heavy dependencies (`kokoro-onnx`, `openai`) must be imported lazily inside their adapter modules so the core package stays lightweight.
- All automated tests must run offline without API keys (use `MockTTSEngine` and synthetic EPUB/PDF fixtures).
- Always preserve copyright/public-domain disclaimers in README, CLI, and Web UI.

## Validation Commands
```powershell
uv run pytest
uv run ruff check src tests
```

## Documentation Maintenance
Whenever you add, move, rename, or remove modules, adapters, endpoints, or CLI commands, update `docs/CODEMAP.md` (and `docs/ARCHITECTURE.md` / `docs/DECISIONS.md` if architecture changes).
