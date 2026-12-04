# PageCast — Roadmap

## v0.1 (Completed)
- [x] Project scaffolding, architecture docs, and copyright disclaimers
- [x] EPUB & PDF ingestion with smart text cleanup and sentence chunking
- [x] Pluggable TTS adapters (`edge`, `kokoro`, `openai`, `mock`)
- [x] `ffmpeg`-backed `.m4b` (chapter markers + cover art) & `.mp3` builder
- [x] Resumable hash-cached conversion pipeline
- [x] Typer CLI (`inspect`, `voices`, `convert`, `serve`)
- [x] FastAPI Web UI with chapter preview, progress tracking, and audio player
- [x] Comprehensive offline pytest suite

## Future Ideas (v0.2+)
- [ ] Built-in Project Gutenberg public-domain sample fetcher (`pagecast demo`)
- [ ] Optional LLM-assisted dialogue attribution for multi-voice narration
- [ ] Docker image & GitHub Actions CI workflow
- [ ] Speech rate / pause tuning per chapter heading
