"""FFmpeg binary discovery (system PATH or bundled imageio-ffmpeg) and duration probing."""

from __future__ import annotations

import re
import shutil
import subprocess
import wave
from functools import lru_cache
from pathlib import Path

from pagecast.exceptions import AudioBuildError

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


@lru_cache(maxsize=1)
def get_ffmpeg_path() -> str:
    """Locate an executable ffmpeg binary, preferring system PATH then imageio-ffmpeg."""
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg

    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except Exception as exc:
        raise AudioBuildError(
            "Could not find ffmpeg on PATH or via imageio-ffmpeg. Install ffmpeg or reinstall imageio-ffmpeg."
        ) from exc

    raise AudioBuildError("No working ffmpeg binary found.")


def run_ffmpeg(args: list[str]) -> subprocess.CompletedProcess[str]:
    """Execute ffmpeg with the given arguments, raising AudioBuildError on failure."""
    cmd = [get_ffmpeg_path(), "-y", "-hide_banner", "-loglevel", "error", *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise AudioBuildError(f"ffmpeg failed (exit {proc.returncode}): {proc.stderr.strip()}")
    return proc


def probe_duration_seconds(audio_path: Path) -> float:
    """Measure audio file duration in seconds without requiring ffprobe."""
    if not audio_path.exists():
        raise AudioBuildError(f"Cannot probe missing audio file: {audio_path}")

    # Fast path for standard PCM WAV files
    if audio_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(audio_path), "rb") as wf:
                rate = wf.getframerate()
                if rate > 0:
                    return wf.getnframes() / float(rate)
        except Exception:
            pass

    cmd = [get_ffmpeg_path(), "-hide_banner", "-i", str(audio_path)]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    match = _DURATION_RE.search(proc.stderr)
    if not match:
        raise AudioBuildError(f"Could not determine duration for '{audio_path.name}'.")
    hours, minutes, seconds = int(match.group(1)), int(match.group(2)), float(match.group(3))
    return hours * 3600.0 + minutes * 60.0 + seconds
