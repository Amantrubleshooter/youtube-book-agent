"""Unit tests for PiperTtsEngine (subprocess mocked — Piper need not be installed)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from youtube_book_agent.domain.ports import TtsEngine
from youtube_book_agent.infrastructure.tts import (
    PiperNotFoundError,
    PiperTtsEngine,
    PiperTtsError,
)


def _ok_runner(output: Path):
    def runner(args, *, input_text: str, timeout: float):
        assert "--model" in args
        assert "--output_file" in args
        assert "--length_scale" in args
        assert input_text.strip()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"RIFF....WAVEfmt ")  # minimal non-empty stub
        return subprocess.CompletedProcess(args=list(args), returncode=0, stdout="", stderr="")

    return runner


def test_engine_satisfies_protocol(tmp_path: Path) -> None:
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"onnx")
    fake_bin = tmp_path / "piper.exe"
    fake_bin.write_text("", encoding="utf-8")
    engine = PiperTtsEngine(
        piper_bin=fake_bin,
        model_path=model,
        runner=_ok_runner(tmp_path / "out.wav"),
    )
    assert isinstance(engine, TtsEngine)


def test_synthesize_writes_audio(tmp_path: Path) -> None:
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"onnx")
    fake_bin = tmp_path / "piper.exe"
    fake_bin.write_text("", encoding="utf-8")
    out = tmp_path / "audio" / "narration.wav"

    engine = PiperTtsEngine(
        piper_bin=fake_bin,
        model_path=model,
        runner=_ok_runner(out),
    )
    result = engine.synthesize("Hello from the script.", out)
    assert result == out
    assert out.is_file()
    assert out.stat().st_size > 0


def test_empty_text_raises(tmp_path: Path) -> None:
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"onnx")
    fake_bin = tmp_path / "piper.exe"
    fake_bin.write_text("", encoding="utf-8")
    engine = PiperTtsEngine(piper_bin=fake_bin, model_path=model, runner=_ok_runner(tmp_path / "x.wav"))
    with pytest.raises(ValueError, match="empty"):
        engine.synthesize("   ", tmp_path / "x.wav")


def test_missing_model_raises(tmp_path: Path) -> None:
    fake_bin = tmp_path / "piper.exe"
    fake_bin.write_text("", encoding="utf-8")
    engine = PiperTtsEngine(
        piper_bin=fake_bin,
        model_path=tmp_path / "missing.onnx",
        runner=_ok_runner(tmp_path / "out.wav"),
    )
    with pytest.raises(PiperNotFoundError, match="model"):
        engine.synthesize("Hello", tmp_path / "out.wav")


def test_missing_binary_path_raises(tmp_path: Path) -> None:
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"onnx")
    engine = PiperTtsEngine(
        piper_bin=tmp_path / "no-such-piper.exe",
        model_path=model,
        runner=_ok_runner(tmp_path / "out.wav"),
    )
    with pytest.raises(PiperNotFoundError, match="executable"):
        engine.synthesize("Hello", tmp_path / "out.wav")


def test_nonzero_exit_raises(tmp_path: Path) -> None:
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"onnx")
    fake_bin = tmp_path / "piper.exe"
    fake_bin.write_text("", encoding="utf-8")
    out = tmp_path / "out.wav"

    def bad_runner(args, *, input_text: str, timeout: float):
        return subprocess.CompletedProcess(
            args=list(args), returncode=1, stdout="", stderr="model load failed"
        )

    engine = PiperTtsEngine(piper_bin=fake_bin, model_path=model, runner=bad_runner)
    with pytest.raises(PiperTtsError, match="exited with code 1"):
        engine.synthesize("Hello", out)


def test_missing_output_file_raises(tmp_path: Path) -> None:
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"onnx")
    fake_bin = tmp_path / "piper.exe"
    fake_bin.write_text("", encoding="utf-8")
    out = tmp_path / "out.wav"

    def silent_success(args, *, input_text: str, timeout: float):
        return subprocess.CompletedProcess(args=list(args), returncode=0, stdout="", stderr="")

    engine = PiperTtsEngine(piper_bin=fake_bin, model_path=model, runner=silent_success)
    with pytest.raises(PiperTtsError, match="did not produce"):
        engine.synthesize("Hello", out)


def test_unsupported_extension_raises(tmp_path: Path) -> None:
    model = tmp_path / "voice.onnx"
    model.write_bytes(b"onnx")
    fake_bin = tmp_path / "piper.exe"
    fake_bin.write_text("", encoding="utf-8")
    engine = PiperTtsEngine(
        piper_bin=fake_bin,
        model_path=model,
        runner=_ok_runner(tmp_path / "out.flac"),
    )
    with pytest.raises(ValueError, match="extension"):
        engine.synthesize("Hello", tmp_path / "out.flac")
