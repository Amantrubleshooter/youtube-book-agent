"""Unit tests for FfmpegVideoRenderer (FFmpeg subprocess mocked)."""

from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import pytest

from youtube_book_agent.domain.ports import VideoRenderer
from youtube_book_agent.infrastructure.video import (
    FfmpegNotFoundError,
    FfmpegVideoRenderer,
    VideoRenderError,
)


def _write_silent_wav(path: Path, *, seconds: float = 2.0, rate: int = 16_000) -> Path:
    frames = int(seconds * rate)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * frames)
    return path


def _touch(path: Path, data: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _ok_runner(output: Path):
    def runner(args, *, timeout: float):
        assert args[0]
        assert "-filter_complex" in args
        fc = args[args.index("-filter_complex") + 1]
        assert "zoompan" in fc
        assert "fade=" in fc
        assert "subtitles=" in fc
        assert "amix=" in fc
        assert "vignette" in fc
        assert str(output) == args[-1]
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"fake-mp4-bytes")
        return subprocess.CompletedProcess(args=list(args), returncode=0, stdout="", stderr="")

    return runner


@pytest.fixture
def assets(tmp_path: Path) -> dict[str, Path]:
    return {
        "audio": _write_silent_wav(tmp_path / "a.wav", seconds=3.0),
        "subs": _touch(tmp_path / "s.srt", b"1\n00:00:00,000 --> 00:00:01,000\nHi\n"),
        "bg": _touch(tmp_path / "bg.jpg", b"\xff\xd8\xff"),
        "bin": _touch(tmp_path / "ffmpeg.exe", b""),
        "out": tmp_path / "out" / "video.mp4",
    }


def test_satisfies_protocol(assets: dict[str, Path]) -> None:
    renderer = FfmpegVideoRenderer(
        ffmpeg_bin=assets["bin"],
        runner=_ok_runner(assets["out"]),
        duration_probe=lambda _p: 3.0,
    )
    assert isinstance(renderer, VideoRenderer)


def test_render_writes_mp4(assets: dict[str, Path]) -> None:
    renderer = FfmpegVideoRenderer(
        ffmpeg_bin=assets["bin"],
        runner=_ok_runner(assets["out"]),
        duration_probe=lambda _p: 3.0,
    )
    result = renderer.render(
        audio_path=assets["audio"],
        subtitles_path=assets["subs"],
        background_path=assets["bg"],
        output_path=assets["out"],
    )
    assert result == assets["out"]
    assert assets["out"].is_file()


def test_missing_background_raises(assets: dict[str, Path], tmp_path: Path) -> None:
    renderer = FfmpegVideoRenderer(
        ffmpeg_bin=assets["bin"],
        runner=_ok_runner(assets["out"]),
        duration_probe=lambda _p: 3.0,
    )
    with pytest.raises(VideoRenderError, match="Background"):
        renderer.render(
            audio_path=assets["audio"],
            subtitles_path=assets["subs"],
            background_path=tmp_path / "missing.jpg",
            output_path=assets["out"],
        )


def test_missing_ffmpeg_binary_raises(assets: dict[str, Path], tmp_path: Path) -> None:
    renderer = FfmpegVideoRenderer(
        ffmpeg_bin=tmp_path / "no-ffmpeg.exe",
        runner=_ok_runner(assets["out"]),
        duration_probe=lambda _p: 3.0,
    )
    with pytest.raises(FfmpegNotFoundError):
        renderer.render(
            audio_path=assets["audio"],
            subtitles_path=assets["subs"],
            background_path=assets["bg"],
            output_path=assets["out"],
        )


def test_ffmpeg_nonzero_exit_raises(assets: dict[str, Path]) -> None:
    def bad_runner(args, *, timeout: float):
        return subprocess.CompletedProcess(
            args=list(args), returncode=1, stdout="", stderr="filter error"
        )

    renderer = FfmpegVideoRenderer(
        ffmpeg_bin=assets["bin"],
        runner=bad_runner,
        duration_probe=lambda _p: 3.0,
    )
    with pytest.raises(VideoRenderError, match="exited with code 1"):
        renderer.render(
            audio_path=assets["audio"],
            subtitles_path=assets["subs"],
            background_path=assets["bg"],
            output_path=assets["out"],
        )


def test_unsupported_extension_raises(assets: dict[str, Path], tmp_path: Path) -> None:
    renderer = FfmpegVideoRenderer(
        ffmpeg_bin=assets["bin"],
        runner=_ok_runner(tmp_path / "out.avi"),
        duration_probe=lambda _p: 3.0,
    )
    with pytest.raises(ValueError, match="extension"):
        renderer.render(
            audio_path=assets["audio"],
            subtitles_path=assets["subs"],
            background_path=assets["bg"],
            output_path=tmp_path / "out.avi",
        )


def test_filter_graph_includes_audiobook_look(assets: dict[str, Path]) -> None:
    captured: dict[str, str] = {}

    def capture_runner(args, *, timeout: float):
        captured["fc"] = args[args.index("-filter_complex") + 1]
        assets["out"].parent.mkdir(parents=True, exist_ok=True)
        assets["out"].write_bytes(b"mp4")
        return subprocess.CompletedProcess(args=list(args), returncode=0, stdout="", stderr="")

    renderer = FfmpegVideoRenderer(
        ffmpeg_bin=assets["bin"],
        fade_seconds=1.5,
        zoom_end=1.1,
        runner=capture_runner,
        duration_probe=lambda _p: 5.0,
    )
    renderer.render(
        audio_path=assets["audio"],
        subtitles_path=assets["subs"],
        background_path=assets["bg"],
        output_path=assets["out"],
    )
    fc = captured["fc"]
    assert "zoompan" in fc
    assert "1.1" in fc
    assert "fade=t=in" in fc
    assert "fade=t=out" in fc
    assert "subtitles=" in fc
    assert "vignette" in fc
    assert "amix=" in fc
    assert "MarginV=90" in fc
