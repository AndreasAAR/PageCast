"""Audio utilities and M4B/MP3 audiobook assembly."""

from pagecast.audio.builder import (
    ChapterAudio,
    build_audiobook,
    concat_audio_files,
    generate_ffmetadata,
    generate_silence_wav,
)
from pagecast.audio.ffmpeg_util import get_ffmpeg_path, probe_duration_seconds

__all__ = [
    "ChapterAudio",
    "build_audiobook",
    "concat_audio_files",
    "generate_ffmetadata",
    "generate_silence_wav",
    "get_ffmpeg_path",
    "probe_duration_seconds",
]
