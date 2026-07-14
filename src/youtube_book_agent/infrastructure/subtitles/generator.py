"""Build SRT/VTT subtitles by proportionally timing script cues to audio length.

For Piper-generated narration, forced alignment is unnecessary in v1: we own both
the script and the audio, so cue durations are weighted by word count across the
measured audio duration.
"""

from __future__ import annotations

import logging
import re
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

DurationProbe = Callable[[Path], float]

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_WORD_RE = re.compile(r"\b\w+\b")


class SubtitleError(Exception):
    """Raised when subtitle generation fails."""


class AudioDurationError(SubtitleError):
    """Raised when audio duration cannot be determined."""


@dataclass(frozen=True, slots=True)
class _Cue:
    index: int
    start: float
    end: float
    text: str


class ProportionalSubtitleGenerator:
    """SubtitleGenerator that distributes script sentences across audio duration."""

    def __init__(
        self,
        *,
        max_cue_chars: int = 84,
        min_cue_seconds: float = 1.0,
        duration_probe: DurationProbe | None = None,
    ) -> None:
        if max_cue_chars < 20:
            raise ValueError("max_cue_chars must be >= 20")
        if min_cue_seconds <= 0:
            raise ValueError("min_cue_seconds must be > 0")
        self._max_cue_chars = max_cue_chars
        self._min_cue_seconds = min_cue_seconds
        self._duration_probe = duration_probe or probe_audio_duration

    def generate(self, *, script_text: str, audio_path: Path, output_path: Path) -> Path:
        text = script_text.strip()
        if not text:
            raise ValueError("script_text must not be empty")

        audio = Path(audio_path)
        if not audio.is_file():
            raise AudioDurationError(f"Audio file not found: {audio}")

        out = Path(output_path)
        fmt = out.suffix.lower()
        if fmt not in {".srt", ".vtt"}:
            raise ValueError(f"Unsupported subtitle extension {out.suffix!r}; use .srt or .vtt")

        duration = self._duration_probe(audio)
        if duration <= 0:
            raise AudioDurationError(f"Audio duration must be positive, got {duration}")

        segments = self._split_cues(text)
        cues = self._time_cues(segments, duration)

        out.parent.mkdir(parents=True, exist_ok=True)
        if fmt == ".srt":
            out.write_text(_render_srt(cues), encoding="utf-8")
        else:
            out.write_text(_render_vtt(cues), encoding="utf-8")

        logger.info(
            "Wrote %s cues (%s, audio=%.2fs) -> %s",
            len(cues),
            fmt,
            duration,
            out,
            extra={"stage": "generate_subtitles", "job_id": "-"},
        )
        return out

    def _split_cues(self, text: str) -> list[str]:
        raw = [p.strip() for p in _SENTENCE_SPLIT.split(text) if p.strip()]
        if not raw:
            raw = [text]

        cues: list[str] = []
        for part in raw:
            if len(part) <= self._max_cue_chars:
                cues.append(part)
                continue
            # Soft-wrap long sentences on word boundaries.
            words = part.split()
            buf: list[str] = []
            size = 0
            for word in words:
                add = len(word) + (1 if buf else 0)
                if buf and size + add > self._max_cue_chars:
                    cues.append(" ".join(buf))
                    buf = [word]
                    size = len(word)
                else:
                    buf.append(word)
                    size += add
            if buf:
                cues.append(" ".join(buf))
        return cues

    def _time_cues(self, segments: list[str], duration: float) -> list[_Cue]:
        weights = [max(1, len(_WORD_RE.findall(seg))) for seg in segments]
        total_weight = float(sum(weights))
        cursor = 0.0
        cues: list[_Cue] = []
        for index, (segment, weight) in enumerate(zip(segments, weights, strict=True)):
            start = cursor
            if index == len(segments) - 1:
                end = duration
            else:
                end = start + (duration * (weight / total_weight))
            if end <= start:
                end = min(duration, start + 0.01)
            # min_cue_seconds is a soft readability hint; never overrun the timeline.
            if (
                index < len(segments) - 1
                and (end - start) < self._min_cue_seconds
                and (start + self._min_cue_seconds) < duration
            ):
                end = start + self._min_cue_seconds
            cues.append(_Cue(index=index + 1, start=start, end=end, text=segment))
            cursor = end
        if cues:
            last = cues[-1]
            cues[-1] = _Cue(index=last.index, start=min(last.start, duration), end=duration, text=last.text)
        return cues


def probe_audio_duration(audio_path: Path) -> float:
    """Return duration in seconds. WAV via stdlib; other formats need a custom probe."""
    path = Path(audio_path)
    suffix = path.suffix.lower()
    if suffix == ".wav":
        try:
            with wave.open(str(path), "rb") as handle:
                frames = handle.getnframes()
                rate = handle.getframerate()
                if rate <= 0:
                    raise AudioDurationError(f"Invalid WAV sample rate in {path}")
                return frames / float(rate)
        except wave.Error as exc:
            raise AudioDurationError(f"Failed to read WAV duration: {path}") from exc
        except OSError as exc:
            raise AudioDurationError(f"Failed to open audio file: {path}") from exc

    raise AudioDurationError(
        f"Unsupported audio format for duration probe: {suffix}. "
        "Use WAV from Piper, or inject a custom duration_probe (e.g. ffprobe)."
    )


def _format_ts(seconds: float, *, vtt: bool) -> str:
    if seconds < 0:
        seconds = 0.0
    millis = int(round(seconds * 1000))
    hours, rem = divmod(millis, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    sep = "." if vtt else ","
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{sep}{ms:03d}"


def _render_srt(cues: list[_Cue]) -> str:
    blocks: list[str] = []
    for cue in cues:
        blocks.append(
            f"{cue.index}\n"
            f"{_format_ts(cue.start, vtt=False)} --> {_format_ts(cue.end, vtt=False)}\n"
            f"{cue.text}"
        )
    return "\n\n".join(blocks) + "\n"


def _render_vtt(cues: list[_Cue]) -> str:
    blocks = ["WEBVTT", ""]
    for cue in cues:
        blocks.append(
            f"{_format_ts(cue.start, vtt=True)} --> {_format_ts(cue.end, vtt=True)}\n{cue.text}"
        )
    return "\n\n".join(blocks).rstrip() + "\n"
