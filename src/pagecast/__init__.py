"""PageCast — Convert public-domain and user-owned EPUB/PDF books into M4B/MP3 audiobooks."""

from pagecast.models import (
    Book,
    Chapter,
    ConversionConfig,
    ConversionResult,
    ProgressEvent,
    VoiceInfo,
)

__version__ = "0.1.0"

__all__ = [
    "Book",
    "Chapter",
    "ConversionConfig",
    "ConversionResult",
    "ProgressEvent",
    "VoiceInfo",
    "__version__",
]
