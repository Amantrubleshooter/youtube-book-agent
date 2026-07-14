"""Unit tests for ProportionalSubtitleGenerator."""

from __future__ import annotations

import wave
from pathlib import Path

import pytest

from youtube_book_agent.domain.ports import SubtitleGenerator
from youtube_book_agent.infrastructure.subtitles import (
    AudioDurationError,
    ProportionalSubtitleGenerator,
)


def _write_silent_wav(path: Path, *, seconds: float = 2.0, rate: int = 16_000) -> Path:
    frames = int(seconds * rate)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * frames)
    return path


@pytest.fixture
def generator() -> ProportionalSubtitleGenerator:
    return ProportionalSubtitleGenerator(max_cue_chars=60, min_cue_seconds=0.5)


def test_satisfies_protocol(generator: ProportionalSubtitleGenerator) -> None:
    assert isinstance(generator, SubtitleGenerator)


def test_writes_srt_with_timed_cues(generator: ProportionalSubtitleGenerator, tmp_path: Path) -> None:
    audio = _write_silent_wav(tmp_path / "n.wav", seconds=4.0)
    out = tmp_path / "subs.srt"
    script = (
        "Habits compound over time. Small changes create remarkable results. "
        "Design your environment to make good habits obvious."
    )
    result = generator.generate(script_text=script, audio_path=audio, output_path=out)
    assert result == out
    content = out.read_text(encoding="utf-8")
    assert "1\n" in content
    assert " --> " in content
    assert "Habits compound" in content
    assert content.strip().endswith((".", "obvious."))


def test_writes_vtt(generator: ProportionalSubtitleGenerator, tmp_path: Path) -> None:
    audio = _write_silent_wav(tmp_path / "n.wav", seconds=2.0)
    out = tmp_path / "subs.vtt"
    generator.generate(
        script_text="Hello world. This is a second sentence.",
        audio_path=audio,
        output_path=out,
    )
    text = out.read_text(encoding="utf-8")
    assert text.startswith("WEBVTT")
    assert "." in text.split("-->")[0]  # VTT uses dot millis


def test_cues_span_full_duration(tmp_path: Path) -> None:
    audio = _write_silent_wav(tmp_path / "n.wav", seconds=3.0)
    gen = ProportionalSubtitleGenerator(min_cue_seconds=0.2)
    out = tmp_path / "subs.srt"
    gen.generate(
        script_text="One. Two. Three.",
        audio_path=audio,
        output_path=out,
    )
    lines = out.read_text(encoding="utf-8").strip().splitlines()
    # Last timing line should end at 00:00:03,000
    timing_lines = [line for line in lines if "-->" in line]
    assert timing_lines[-1].endswith("00:00:03,000")


def test_empty_script_raises(generator: ProportionalSubtitleGenerator, tmp_path: Path) -> None:
    audio = _write_silent_wav(tmp_path / "n.wav")
    with pytest.raises(ValueError, match="script_text"):
        generator.generate(script_text="  ", audio_path=audio, output_path=tmp_path / "a.srt")


def test_missing_audio_raises(generator: ProportionalSubtitleGenerator, tmp_path: Path) -> None:
    with pytest.raises(AudioDurationError, match="not found"):
        generator.generate(
            script_text="Hello.",
            audio_path=tmp_path / "missing.wav",
            output_path=tmp_path / "a.srt",
        )


def test_unsupported_subtitle_extension(
    generator: ProportionalSubtitleGenerator, tmp_path: Path
) -> None:
    audio = _write_silent_wav(tmp_path / "n.wav")
    with pytest.raises(ValueError, match="extension"):
        generator.generate(
            script_text="Hello.",
            audio_path=audio,
            output_path=tmp_path / "a.ass",
        )


def test_custom_duration_probe(tmp_path: Path) -> None:
    audio = tmp_path / "fake.mp3"
    audio.write_bytes(b"not-a-real-mp3")
    gen = ProportionalSubtitleGenerator(duration_probe=lambda _p: 5.0)
    out = tmp_path / "subs.srt"
    gen.generate(script_text="Custom probe works well here.", audio_path=audio, output_path=out)
    assert "00:00:05,000" in out.read_text(encoding="utf-8")


def test_long_sentence_is_wrapped(tmp_path: Path) -> None:
    audio = _write_silent_wav(tmp_path / "n.wav", seconds=5.0)
    gen = ProportionalSubtitleGenerator(max_cue_chars=40, min_cue_seconds=0.3)
    long = " ".join(["word"] * 30) + "."
    out = tmp_path / "subs.srt"
    gen.generate(script_text=long, audio_path=audio, output_path=out)
    content = out.read_text(encoding="utf-8")
    # More than one cue index expected.
    assert "\n2\n" in content or content.count("-->") >= 2
