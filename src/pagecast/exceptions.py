"""Typed exception hierarchy for PageCast."""


class PageCastError(Exception):
    """Base exception for all PageCast errors."""


class IngestionError(PageCastError):
    """Raised when a book cannot be parsed or yields no readable chapters."""


class UnsupportedFormatError(IngestionError):
    """Raised when an input file extension is not supported."""


class TTSError(PageCastError):
    """Raised when a TTS engine fails to initialize or synthesize audio."""


class AudioBuildError(PageCastError):
    """Raised when ffmpeg fails to probe, concatenate, or mux audiobook output."""
