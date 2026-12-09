"""Audiobook assembly: silence pacing, chapter concatenation, loudness mastering, and M4B/MP3 muxing."""

from __future__ import annotations

import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pagecast.audio.ffmpeg_util import probe_duration_seconds, run_ffmpeg
from pagecast.exceptions import AudioBuildError

_WORK_SAMPLE_RATE = 24000


@dataclass(slots=True)
class ChapterAudio:
    """An assembled single-chapter audio file with its measured duration."""

    index: int
    title: str
    audio_path: Path
    duration_seconds: float


def generate_silence_wav(duration_ms: int, output_path: Path, sample_rate: int = _WORK_SAMPLE_RATE) -> Path:
    """Generate a deterministic PCM WAV silence clip of `duration_ms` milliseconds."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    n_frames = max(1, int(sample_rate * (max(0, duration_ms) / 1000.0)))
    with wave.open(str(output_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * n_frames)
    return output_path


def _escape_ffmetadata(value: str) -> str:
    """Escape special characters required by FFmpeg's FFMETADATA1 format."""
    for ch in ("\\", "=", ";", "#", "\n"):
        value = value.replace(ch, f"\\{ch}" if ch != "\n" else " ")
    return value.strip()


def _write_concat_list(files: list[Path], list_path: Path) -> None:
    """Write an ffmpeg concat demuxer manifest using forward-slash POSIX paths."""
    lines = []
    for f in files:
        escaped = f.resolve().as_posix().replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def concat_audio_files(
    inputs: list[Path],
    output_path: Path,
    *,
    pause_ms: int = 0,
    pause_after_first_ms: int | None = None,
    pauses_ms: list[int] | None = None,
    trailing_pause_ms: int = 0,
) -> Path:
    """Concatenate audio files into a normalized 24kHz mono WAV with optional silence pauses.

    Args:
        inputs: Ordered list of audio files (any ffmpeg-supported format).
        output_path: Destination WAV path.
        pause_ms: Default silence inserted between consecutive clips (e.g. paragraph breaks).
        pause_after_first_ms: Optional distinct pause after the first clip (e.g. after a chapter title).
        pauses_ms: Optional explicit per-gap pause durations (length `len(inputs) - 1`). Overrides
            `pause_ms` and `pause_after_first_ms` when provided.
        trailing_pause_ms: Optional silence appended at the end (e.g. inter-chapter breath).
    """
    if not inputs:
        raise AudioBuildError("Cannot concatenate an empty list of audio files.")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="pagecast_concat_") as tmp:
        tmp_dir = Path(tmp)
        normalized: list[Path] = []

        # Normalize each chunk to uniform 24kHz mono PCM WAV and trim awkward trailing/leading dead air
        for i, src in enumerate(inputs):
            norm_path = tmp_dir / f"part_{i:05d}.wav"
            run_ffmpeg(
                [
                    "-i",
                    str(src),
                    "-ac",
                    "1",
                    "-ar",
                    str(_WORK_SAMPLE_RATE),
                    "-c:a",
                    "pcm_s16le",
                    str(norm_path),
                ]
            )
            normalized.append(norm_path)

        # Build sequence with calibrated silence clips
        silence_cache: dict[int, Path] = {}

        def get_silence(ms: int) -> Path:
            if ms not in silence_cache:
                silence_cache[ms] = generate_silence_wav(ms, tmp_dir / f"silence_{ms}ms.wav")
            return silence_cache[ms]

        sequence: list[Path] = []
        for idx, clip in enumerate(normalized):
            sequence.append(clip)
            if idx < len(normalized) - 1:
                if pauses_ms is not None and idx < len(pauses_ms):
                    gap = pauses_ms[idx]
                elif idx == 0 and pause_after_first_ms is not None:
                    gap = pause_after_first_ms
                else:
                    gap = pause_ms
                if gap > 0:
                    sequence.append(get_silence(gap))

        if trailing_pause_ms > 0:
            sequence.append(get_silence(trailing_pause_ms))

        list_file = tmp_dir / "concat.txt"
        _write_concat_list(sequence, list_file)
        run_ffmpeg(
            [
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c",
                "copy",
                str(output_path),
            ]
        )
    return output_path


def generate_ffmetadata(
    *,
    title: str,
    author: str,
    chapters: list[ChapterAudio],
) -> str:
    """Build an FFMETADATA1 document containing book metadata and millisecond chapter markers."""
    lines = [
        ";FFMETADATA1",
        f"title={_escape_ffmetadata(title)}",
        f"artist={_escape_ffmetadata(author)}",
        f"album={_escape_ffmetadata(title)}",
        "genre=Audiobook",
        "",
    ]

    cursor_ms = 0
    for ch in chapters:
        dur_ms = max(1, int(round(ch.duration_seconds * 1000)))
        end_ms = cursor_ms + dur_ms
        lines.extend(
            [
                "[CHAPTER]",
                "TIMEBASE=1/1000",
                f"START={cursor_ms}",
                f"END={end_ms}",
                f"title={_escape_ffmetadata(ch.title)}",
                "",
            ]
        )
        cursor_ms = end_ms

    return "\n".join(lines)


def _voice_filter_chain(normalize_audio: bool, warm_mastering: bool) -> str:
    """Build the ffmpeg voice mastering filter chain (warmth + de-essing + compression + loudnorm)."""
    filters: list[str] = []
    if warm_mastering:
        filters.extend(
            [
                "highpass=f=70",
                # Subtle low-mid vocal warmth (SM7B proximity-effect feel)
                "equalizer=f=180:width_type=o:width=1.2:g=2.2",
                # Soften harsh digital presence
                "equalizer=f=3200:width_type=o:width=1.5:g=-1.2",
                # Gentle de-essing to tame sharp 's'/'sh' sibilance in headphones
                "equalizer=f=6500:width_type=o:width=1.2:g=-3.0",
                # Light glue compression for intimate, even narration
                "acompressor=threshold=-20dB:ratio=2.0:attack=15:release=180",
            ]
        )
    if normalize_audio:
        filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")
    return ",".join(filters)


def _ambience_filter_expr(ambience: Literal["none", "room", "rain"], duration_seconds: float) -> str | None:
    """Return a procedural ffmpeg anoisesrc filter chain for studio room tone or cozy rain."""
    dur = max(0.5, duration_seconds + 0.5)
    fade_out_start = max(0.0, duration_seconds - 1.5)

    if ambience == "room":
        # Whisper-quiet warm low-frequency studio floor (~ -55 dB) to remove sterile dead-air cuts
        return f"anoisesrc=d={dur:.2f}:c=brown:r={_WORK_SAMPLE_RATE}:a=0.0018,lowpass=f=380,highpass=f=40"
    if ambience == "rain":
        # Soft rainy-evening window ambience (~ -30 dB) with gentle slow swell and fade in/out
        fade_in_dur = min(1.2, duration_seconds / 3.0)
        fade_out_dur = min(1.5, duration_seconds / 3.0)
        return (
            f"anoisesrc=d={dur:.2f}:c=pink:r={_WORK_SAMPLE_RATE}:a=0.016,"
            "highpass=f=220,lowpass=f=3200,tremolo=f=0.18:d=0.25,"
            f"afade=t=in:st=0:d={fade_in_dur:.2f},"
            f"afade=t=out:st={fade_out_start:.2f}:d={fade_out_dur:.2f}"
        )
    return None


def build_audiobook(
    *,
    chapters: list[ChapterAudio],
    output_path: Path,
    title: str,
    author: str,
    output_format: Literal["m4b", "mp3"] = "m4b",
    cover_bytes: bytes | None = None,
    cover_ext: str = ".jpg",
    normalize_audio: bool = True,
    warm_mastering: bool = True,
    ambience: Literal["none", "room", "rain"] = "room",
) -> tuple[Path, float]:
    """Assemble chapter audio files into a mastered .m4b (with chapters & cover) or .mp3."""
    if not chapters:
        raise AudioBuildError("Cannot build audiobook with 0 chapters.")

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="pagecast_build_") as tmp:
        tmp_dir = Path(tmp)

        # Concatenate all chapter WAVs into one master track
        master_wav = tmp_dir / "master.wav"
        concat_audio_files([c.audio_path for c in chapters], master_wav)
        total_duration = probe_duration_seconds(master_wav)

        # Write FFMETADATA1 chapter & book tags
        meta_path = tmp_dir / "metadata.txt"
        meta_path.write_text(
            generate_ffmetadata(title=title, author=author, chapters=chapters),
            encoding="utf-8",
        )

        cover_path: Path | None = None
        if cover_bytes:
            ext = cover_ext if cover_ext.startswith(".") else f".{cover_ext}"
            if ext.lower() not in (".jpg", ".jpeg", ".png"):
                ext = ".jpg"
            cover_path = tmp_dir / f"cover{ext}"
            cover_path.write_bytes(cover_bytes)

        voice_chain = _voice_filter_chain(
            normalize_audio=normalize_audio,
            warm_mastering=warm_mastering,
        )
        amb_expr = _ambience_filter_expr(ambience, total_duration)

        if amb_expr is not None:
            voice_node = f"[0:a]{voice_chain}[v]" if voice_chain else "[0:a]anull[v]"
            filter_complex = (
                f"{voice_node};{amb_expr}[amb];"
                "[v][amb]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[aout]"
            )
            audio_map = "[aout]"
            audio_filter_args = ["-filter_complex", filter_complex]
        else:
            audio_map = "0:a"
            audio_filter_args = ["-af", voice_chain] if voice_chain else []

        if output_format == "m4b":
            args = [
                "-i",
                str(master_wav),
                "-i",
                str(meta_path),
            ]
            if cover_path is not None:
                args.extend(["-i", str(cover_path)])
                args.extend(
                    [
                        *audio_filter_args,
                        "-map",
                        audio_map,
                        "-map",
                        "2:v",
                        "-map_metadata",
                        "1",
                        "-map_chapters",
                        "1",
                        "-c:a",
                        "aac",
                        "-b:a",
                        "96k",
                        "-c:v",
                        "copy",
                        "-disposition:v:0",
                        "attached_pic",
                    ]
                )
            else:
                args.extend(
                    [
                        *audio_filter_args,
                        "-map",
                        audio_map,
                        "-map_metadata",
                        "1",
                        "-map_chapters",
                        "1",
                        "-c:a",
                        "aac",
                        "-b:a",
                        "96k",
                    ]
                )
            args.extend(["-movflags", "+faststart", "-f", "mp4", str(output_path)])
            run_ffmpeg(args)
        else:
            args = [
                "-i",
                str(master_wav),
                "-i",
                str(meta_path),
                *audio_filter_args,
                "-map",
                audio_map,
                "-map_metadata",
                "1",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "128k",
                str(output_path),
            ]
            run_ffmpeg(args)

    return output_path, total_duration
