"""Protocol definition for book format parsers."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from pagecast.models import Book


class BookParser(Protocol):
    """Extracts structured chapters and metadata from an ebook file."""

    def parse(self, path: Path, *, skip_code: bool = True) -> Book:
        """Parse the given file into a Book with ordered chapters."""
        ...
