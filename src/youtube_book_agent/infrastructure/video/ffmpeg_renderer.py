"""Render a YouTube audiobook-style MP4 (Limitless Audiobook pattern)."""

from __future__ import annotations

import logging
import shutil
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from youtube_book_agent.infrastructure.subtitles.generator import probe_audio_duration

logger = logging.getLogger(__name__)

Runner = Callable[..., subprocess.CompletedProcess[str]]
DurationProbe = Callable[[Path], float]


class VideoRenderError(Exception):
    """Raised when FFmpeg video rendering fails."""


class FfmpegNotFoundError(VideoRenderError):
    """Raised when the FFmpeg binary cannot be found."""


class FfmpegVideoRenderer:
    """Compose an audiobook-channel style video.

    Pattern inspired by popular YouTube audiobook channels:
    - dark cinematic still with very slow Ken Burns zoom
    - soft vignette + slight darkening
    - large bottom-centered captions
    - gentle fade in/out
    - quiet ambient bed under narration
    """

    def __init__(
        self,
        *,
        ffmpeg_bin: Path | str = "ffmpeg",
        width: int = 1920,
        height: int = 1080,
        fps: int = 25,
        fade_seconds: float = 1.5,
        zoom_end: float = 1.10,
        ambient_volume: float = 0.045,
        timeout_seconds: float = 3600.0,
        runner: Runner | None = None,
        duration_probe: DurationProbe | None = None,
    ) -> None:
        if width < 320 or height < 240:
            raise ValueError("width/height too small for YouTube output")
        if fps < 1:
            raise ValueError("fps must be >= 1")
        if fade_seconds < 0:
            raise ValueError("fade_seconds must be >= 0")
        if zoom_end < 1.0:
            raise ValueError("zoom_end must be >= 1.0")
        if ambient_volume < 0:
            raise ValueError("ambient_volume must be >= 0")
        self._ffmpeg_bin = Path(ffmpeg_bin)
        self._width = width
        self._height = height
        self._fps = fps
        self._fade_seconds = fade_seconds
        self._zoom_end = zoom_end
        self._ambient_volume = ambient_volume
        self._timeout = timeout_seconds
        self._runner = runner or _default_runner
        self._duration_probe = duration_probe or probe_audio_duration

    def render(
        self,
        *,
        audio_path: Path,
        subtitles_path: Path,
        background_path: Path,
        output_path: Path,
    ) -> Path:
        audio = Path(audio_path)
        subs = Path(subtitles_path)
        background = Path(background_path)
        out = Path(output_path)

        self._validate_inputs(audio=audio, subs=subs, background=background, out=out)
        duration = self._duration_probe(audio)
        if duration <= 0:
            raise VideoRenderError(f"Audio duration must be positive, got {duration}")

        effective_timeout = max(self._timeout, duration * 4.0 + 180.0)
        executable = self._resolve_executable()
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists():
            out.unlink()

        filter_complex = self._build_filter_complex(duration=duration, subtitles_path=subs)
        args = [
            executable,
            "-y",
            "-loop",
            "1",
            "-framerate",
            str(self._fps),
            "-i",
            str(background),
            "-i",
            str(audio),
            "-f",
            "lavfi",
            "-i",
            f"anoisesrc=color=brown:amplitude=0.03:duration={duration:.3f}",
            "-filter_complex",
            filter_complex,
            "-map",
            "[vout]",
            "-map",
            "[aout]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-tune",
            "stillimage",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(out),
        ]

        logger.info(
            "Rendering audiobook-style video (%.2fs, timeout=%.0fs) -> %s",
            duration,
            effective_timeout,
            out,
            extra={"stage": "render_video", "job_id": "-"},
        )

        try:
            completed = self._runner(args, timeout=effective_timeout)
        except subprocess.TimeoutExpired as exc:
            raise VideoRenderError(
                f"FFmpeg timed out after {effective_timeout:.0f}s while writing {out}"
            ) from exc
        except FileNotFoundError as exc:
            raise FfmpegNotFoundError(
                f"FFmpeg executable not found: {executable}. Install FFmpeg and set FFMPEG_PATH."
            ) from exc
        except OSError as exc:
            raise VideoRenderError(f"Failed to launch FFmpeg: {exc}") from exc

        if completed.returncode != 0:
            stderr = (completed.stderr or "").strip()
            raise VideoRenderError(
                f"FFmpeg exited with code {completed.returncode}"
                + (f": {stderr[:800]}" if stderr else "")
            )

        if not out.is_file() or out.stat().st_size == 0:
            raise VideoRenderError(f"FFmpeg did not produce a video file at {out}")

        logger.info(
            "FFmpeg wrote %s bytes to %s",
            out.stat().st_size,
            out,
            extra={"stage": "render_video", "job_id": "-"},
        )
        return out

    def _validate_inputs(
        self,
        *,
        audio: Path,
        subs: Path,
        background: Path,
        out: Path,
    ) -> None:
        if not audio.is_file():
            raise VideoRenderError(f"Audio file not found: {audio}")
        if not subs.is_file():
            raise VideoRenderError(f"Subtitles file not found: {subs}")
        if not background.is_file():
            raise VideoRenderError(f"Background image not found: {background}")
        if out.suffix.lower() not in {".mp4", ".mov", ".mkv"}:
            raise ValueError(f"Unsupported video extension {out.suffix!r}; use .mp4")

    def _build_filter_complex(self, *, duration: float, subtitles_path: Path) -> str:
        total_frames = max(1, int(round(duration * self._fps)))
        zoom_step = (self._zoom_end - 1.0) / max(total_frames - 1, 1)
        fade_out_start = max(0.0, duration - self._fade_seconds)

        # Modest upscale for slow zoom (keeps long renders affordable).
        pre_w = max(self._width + 240, int(self._width * 1.15))
        pre_h = int(pre_w * self._height / self._width)

        video_chain = [
            f"scale={pre_w}:-1",
            f"crop={pre_w}:{pre_h}",
            (
                f"zoompan=z='min(zoom+{zoom_step:.10f},{self._zoom_end})':"
                f"d=1:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
                f"s={self._width}x{self._height}:fps={self._fps}"
            ),
            # Cinematic grade: slightly darker, less saturated.
            "eq=brightness=-0.06:saturation=0.82:contrast=1.05",
            "vignette=PI/5",
        ]
        if self._fade_seconds > 0:
            video_chain.append(f"fade=t=in:st=0:d={self._fade_seconds}")
            video_chain.append(f"fade=t=out:st={fade_out_start:.3f}:d={self._fade_seconds}")

        sub_path = _escape_subtitles_path(subtitles_path)
        # Large bottom captions with soft box — typical audiobook-channel look.
        video_chain.append(
            f"subtitles='{sub_path}':"
            "force_style='"
            "FontName=Arial,"
            "FontSize=30,"
            "Bold=0,"
            "PrimaryColour=&H00FFFFFF,"
            "OutlineColour=&H00000000,"
            "BackColour=&H90000000,"
            "BorderStyle=3,"
            "Outline=0,"
            "Shadow=0,"
            "Alignment=2,"
            "MarginV=90,"
            "MarginL=120,"
            "MarginR=120"
            "'"
        )

        video = "[0:v]" + ",".join(video_chain) + "[vout]"
        audio = (
            f"[2:a]lowpass=f=280,volume={self._ambient_volume:.4f}[amb];"
            f"[1:a]volume=1.0[voice];"
            f"[voice][amb]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]"
        )
        return f"{video};{audio}"

    def _resolve_executable(self) -> str:
        raw = str(self._ffmpeg_bin)
        if self._ffmpeg_bin.is_absolute() or len(self._ffmpeg_bin.parts) > 1:
            if not self._ffmpeg_bin.is_file():
                raise FfmpegNotFoundError(f"FFmpeg executable not found: {self._ffmpeg_bin}")
            return str(self._ffmpeg_bin)
        resolved = shutil.which(raw)
        if resolved is None:
            raise FfmpegNotFoundError(
                f"FFmpeg executable not found on PATH: {raw!r}. Install FFmpeg and set FFMPEG_PATH."
            )
        return resolved


def _escape_subtitles_path(path: Path) -> str:
    """Escape a filesystem path for FFmpeg's subtitles filter."""
    text = path.resolve().as_posix()
    text = text.replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
    return text


def _default_runner(args: Sequence[str], *, timeout: float) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(args),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
