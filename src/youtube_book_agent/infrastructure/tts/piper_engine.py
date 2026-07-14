"""Piper CLI text-to-speech engine."""

from __future__ import annotations

import logging
import shutil
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

logger = logging.getLogger(__name__)

# Injectable for unit tests: (args, input_text, timeout) -> CompletedProcess-like
Runner = Callable[..., subprocess.CompletedProcess[str]]


class PiperTtsError(Exception):
    """Raised when Piper synthesis fails."""


class PiperNotFoundError(PiperTtsError):
    """Raised when the Piper binary or voice model is missing."""


class PiperTtsEngine:
    """Synthesize narration audio by invoking the Piper CLI.

    Typical command::

        piper --model MODEL.onnx --output_file out.wav

    with utterance text supplied on stdin.
    """

    def __init__(
        self,
        *,
        piper_bin: Path | str,
        model_path: Path,
        length_scale: float = 1.25,
        timeout_seconds: float = 600.0,
        runner: Runner | None = None,
    ) -> None:
        if length_scale <= 0:
            raise ValueError("length_scale must be > 0")
        self._piper_bin = Path(piper_bin)
        self._model_path = Path(model_path)
        self._length_scale = length_scale
        self._timeout = timeout_seconds
        self._runner = runner or _default_runner

    def synthesize(self, text: str, output_path: Path) -> Path:
        utterance = text.strip()
        if not utterance:
            raise ValueError("TTS text must not be empty")

        out = Path(output_path)
        if out.suffix.lower() not in {".wav", ".mp3", ".ogg"}:
            raise ValueError(
                f"Unsupported audio extension {out.suffix!r}; use .wav (recommended for Piper)"
            )

        executable = self._resolve_executable()
        if not self._model_path.is_file():
            raise PiperNotFoundError(
                f"Piper voice model not found: {self._model_path}. "
                "Download an .onnx model and set PIPER_MODEL_PATH in .env"
            )

        out.parent.mkdir(parents=True, exist_ok=True)
        # Remove stale output so we never return a previous run's file on failure.
        if out.exists():
            out.unlink()

        args: list[str] = [
            executable,
            "--model",
            str(self._model_path),
            "--output_file",
            str(out),
            "--length_scale",
            f"{self._length_scale:.3f}",
        ]

        logger.info(
            "Running Piper TTS (%s chars, length_scale=%.2f) -> %s",
            len(utterance),
            self._length_scale,
            out,
            extra={"stage": "synthesize_speech", "job_id": "-"},
        )

        try:
            completed = self._runner(
                args,
                input_text=utterance,
                timeout=self._timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise PiperTtsError(
                f"Piper timed out after {self._timeout:.0f}s while writing {out}"
            ) from exc
        except UnicodeEncodeError as exc:
            raise PiperTtsError(
                "Failed to send narration text to Piper (encoding). "
                "Hindi/Unicode scripts require UTF-8 stdin — update Piper runner."
            ) from exc
        except FileNotFoundError as exc:
            raise PiperNotFoundError(
                f"Piper executable not found: {executable}. Install Piper and set PIPER_BIN."
            ) from exc
        except OSError as exc:
            raise PiperTtsError(f"Failed to launch Piper: {exc}") from exc

        if completed.returncode != 0:
            stderr = (completed.stderr or "").strip()
            raise PiperTtsError(
                f"Piper exited with code {completed.returncode}"
                + (f": {stderr[:500]}" if stderr else "")
            )

        if not out.is_file() or out.stat().st_size == 0:
            raise PiperTtsError(f"Piper did not produce an audio file at {out}")

        logger.info(
            "Piper wrote %s bytes to %s",
            out.stat().st_size,
            out,
            extra={"stage": "synthesize_speech", "job_id": "-"},
        )
        return out

    def _resolve_executable(self) -> str:
        raw = str(self._piper_bin)
        # Absolute / relative path with separators → must exist as a file.
        if self._piper_bin.is_absolute() or len(self._piper_bin.parts) > 1:
            if not self._piper_bin.is_file():
                raise PiperNotFoundError(f"Piper executable not found: {self._piper_bin}")
            return str(self._piper_bin)

        # Bare command name → resolve on PATH.
        resolved = shutil.which(raw)
        if resolved is None:
            raise PiperNotFoundError(
                f"Piper executable not found on PATH: {raw!r}. Install Piper and set PIPER_BIN."
            )
        return resolved


def _default_runner(
    args: Sequence[str],
    *,
    input_text: str,
    timeout: float,
) -> subprocess.CompletedProcess[str]:
    # Force UTF-8 so Hindi/Devanagari (and other non-cp1252 text) survives on Windows.
    return subprocess.run(
        list(args),
        input=input_text,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
