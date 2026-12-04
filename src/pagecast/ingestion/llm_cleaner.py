"""Selective lightweight LLM rewriter for math formulas and symbol-heavy passages.

Instead of sending an entire book through an LLM (slow, expensive, hallucination-prone),
`SelectiveLLMCleaner` scans paragraphs with `contains_math_or_formula()` and ONLY escalates
flagged paragraphs to a lightweight OpenAI-compatible model (local Ollama or cloud API),
with SHA-256 disk caching for resumability.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import httpx

from pagecast.ingestion.cleaner import contains_math_or_formula

_SYSTEM_PROMPT = (
    "You prepare book passages for audiobook narration. "
    "Rewrite ONLY mathematical formulas, equations, LaTeX, or dense symbol expressions into "
    "clear, natural spoken English (for example, 'E = mc^2' -> 'E equals m c squared', "
    "'\\frac{a}{b}' -> 'a divided by b'). "
    "Keep all surrounding prose verbatim. Do not add commentary, notes, or markdown. "
    "Return only the rewritten passage."
)


class TextRewriter(Protocol):
    """Minimal async interface for rewriting hard-to-listen-to passages into spoken English."""

    model_id: str

    async def rewrite_for_speech(self, paragraph: str) -> str:
        """Rewrite a single flagged paragraph into natural spoken prose."""
        ...


class OpenAICompatibleRewriter:
    """Lightweight LLM client compatible with local Ollama, LM Studio, OpenAI, Groq, etc."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.model_id = (
            model
            or os.environ.get("PAGECAST_LLM_MODEL")
            or ("gpt-4o-mini" if os.environ.get("OPENAI_API_KEY") else "qwen2.5:3b")
        )
        default_url = (
            "https://api.openai.com/v1"
            if os.environ.get("OPENAI_API_KEY") and not os.environ.get("PAGECAST_LLM_BASE_URL")
            else "http://localhost:11434/v1"
        )
        self.base_url = (base_url or os.environ.get("PAGECAST_LLM_BASE_URL") or default_url).rstrip("/")
        self.api_key = (
            api_key or os.environ.get("PAGECAST_LLM_API_KEY") or os.environ.get("OPENAI_API_KEY") or "ollama"
        )
        self.timeout_seconds = timeout_seconds

    async def rewrite_for_speech(self, paragraph: str) -> str:
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model_id,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": paragraph},
            ],
        }
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.post(url, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()

        choices = data.get("choices") or []
        if not choices:
            return paragraph
        content = (choices[0].get("message") or {}).get("content") or ""
        cleaned = content.strip()
        return cleaned or paragraph


class MockRewriter:
    """Deterministic offline rewriter for unit and pipeline testing."""

    model_id = "mock-rewriter"

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def rewrite_for_speech(self, paragraph: str) -> str:
        self.calls.append(paragraph)
        rewritten = (
            paragraph.replace("$E = mc^2$", "E equals m c squared")
            .replace("E = mc^2", "E equals m c squared")
            .replace("≈", " is approximately ")
        )
        return f"[spoken] {rewritten}" if rewritten == paragraph else rewritten


@dataclass(slots=True)
class LLMCleanStats:
    paragraphs_scanned: int = 0
    paragraphs_escalated: int = 0
    cache_hits: int = 0
    fallbacks: int = 0


class SelectiveLLMCleaner:
    """Escalates only formula/math-heavy paragraphs to a lightweight LLM with SHA-256 caching."""

    def __init__(self, rewriter: TextRewriter, cache_dir: Path | None = None) -> None:
        self.rewriter = rewriter
        self.cache_dir = cache_dir
        if self.cache_dir is not None:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.stats = LLMCleanStats()

    def _cache_file(self, paragraph: str) -> Path | None:
        if self.cache_dir is None:
            return None
        digest = hashlib.sha256(f"{self.rewriter.model_id}|{paragraph}".encode()).hexdigest()
        return self.cache_dir / f"llm_{digest}.txt"

    async def clean_chapter_text(self, text: str) -> str:
        """Scan chapter paragraphs; rewrite only formula-bearing ones, leaving normal prose untouched."""
        if not text:
            return text

        output_paragraphs: list[str] = []
        for para in text.split("\n\n"):
            self.stats.paragraphs_scanned += 1
            if not contains_math_or_formula(para):
                output_paragraphs.append(para)
                continue

            cache_path = self._cache_file(para)
            if cache_path is not None and cache_path.exists():
                self.stats.cache_hits += 1
                output_paragraphs.append(cache_path.read_text(encoding="utf-8"))
                continue

            self.stats.paragraphs_escalated += 1
            try:
                rewritten = await self.rewriter.rewrite_for_speech(para)
            except Exception:
                # Never crash a long book conversion over a single optional LLM rewrite failure
                self.stats.fallbacks += 1
                output_paragraphs.append(para)
                continue

            if cache_path is not None:
                cache_path.write_text(rewritten, encoding="utf-8")
            output_paragraphs.append(rewritten)

        return "\n\n".join(output_paragraphs)
