"""Piper voice catalog for Indian English + Hindi narration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from youtube_book_agent.infrastructure.config import Settings

_HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main"


@dataclass(frozen=True, slots=True)
class VoiceInfo:
    id: str
    label: str
    gender: str
    language: str  # english | hindi
    model_filename: str
    download_url: str
    config_url: str
    available: bool = False


# Clear English voices (good for Indian audience) + Hindi voices.
_VOICE_SPECS: tuple[dict[str, str], ...] = (
    {
        "id": "en_female_lessac",
        "label": "English · Female (Lessac) — clear US",
        "gender": "female",
        "language": "english",
        "model_filename": "en_US-lessac-medium.onnx",
        "rel": "en/en_US/lessac/medium/en_US-lessac-medium",
    },
    {
        "id": "en_male_ryan",
        "label": "English · Male (Ryan) — clear US",
        "gender": "male",
        "language": "english",
        "model_filename": "en_US-ryan-medium.onnx",
        "rel": "en/en_US/ryan/medium/en_US-ryan-medium",
    },
    {
        "id": "en_female_amy",
        "label": "English · Female (Amy) — soft US",
        "gender": "female",
        "language": "english",
        "model_filename": "en_US-amy-medium.onnx",
        "rel": "en/en_US/amy/medium/en_US-amy-medium",
    },
    {
        "id": "en_male_joe",
        "label": "English · Male (Joe) — natural US",
        "gender": "male",
        "language": "english",
        "model_filename": "en_US-joe-medium.onnx",
        "rel": "en/en_US/joe/medium/en_US-joe-medium",
    },
    {
        "id": "en_female_jenny",
        "label": "English · Female (Jenny) — clear British",
        "gender": "female",
        "language": "english",
        "model_filename": "en_GB-jenny_dioco-medium.onnx",
        "rel": "en/en_GB/jenny_dioco/medium/en_GB-jenny_dioco-medium",
    },
    {
        "id": "hi_female_priyamvada",
        "label": "Hindi · Female (Priyamvada)",
        "gender": "female",
        "language": "hindi",
        "model_filename": "hi_IN-priyamvada-medium.onnx",
        "rel": "hi/hi_IN/priyamvada/medium/hi_IN-priyamvada-medium",
    },
    {
        "id": "hi_male_pratham",
        "label": "Hindi · Male (Pratham)",
        "gender": "male",
        "language": "hindi",
        "model_filename": "hi_IN-pratham-medium.onnx",
        "rel": "hi/hi_IN/pratham/medium/hi_IN-pratham-medium",
    },
    {
        "id": "hi_male_rohan",
        "label": "Hindi · Male (Rohan)",
        "gender": "male",
        "language": "hindi",
        "model_filename": "hi_IN-rohan-medium.onnx",
        "rel": "hi/hi_IN/rohan/medium/hi_IN-rohan-medium",
    },
)

_LEGACY_VOICE_IDS = {
    "female": "en_female_lessac",
    "male": "en_male_ryan",
}


def _spec_map() -> dict[str, dict[str, str]]:
    return {s["id"]: s for s in _VOICE_SPECS}


def normalize_voice_id(voice: str) -> str:
    return _LEGACY_VOICE_IDS.get(voice, voice)


def models_dir(settings: Settings) -> Path:
    """Directory that holds Piper .onnx voice models."""
    return Path(settings.piper_model_path).resolve().parent


def voice_download_urls(voice_id: str) -> tuple[str, str]:
    spec = _spec_map().get(normalize_voice_id(voice_id))
    if spec is None:
        raise ValueError(f"Unknown voice: {voice_id}")
    rel = spec["rel"]
    return f"{_HF}/{rel}.onnx", f"{_HF}/{rel}.onnx.json"


def resolve_voice_model(settings: Settings, voice: str) -> Path:
    """Return the .onnx path for a voice id."""
    voice_id = normalize_voice_id(voice)
    specs = _spec_map()
    if voice_id not in specs:
        raise ValueError(f"Unknown voice: {voice}")
    filename = specs[voice_id]["model_filename"]
    candidate = models_dir(settings) / filename
    if candidate.is_file():
        return candidate
    # Default configured model maps to Lessac female.
    default = Path(settings.piper_model_path).resolve()
    if voice_id == "en_female_lessac" and default.is_file():
        return default
    raise FileNotFoundError(
        f"Voice model not found for '{voice_id}': {candidate}. "
        "Download the Piper .onnx model into the models/ folder."
    )


def list_voices(settings: Settings, *, language: str | None = None) -> list[VoiceInfo]:
    root = models_dir(settings)
    default = Path(settings.piper_model_path)
    voices: list[VoiceInfo] = []
    for spec in _VOICE_SPECS:
        if language and spec["language"] != language:
            continue
        path = root / spec["model_filename"]
        available = path.is_file() or (
            spec["id"] == "en_female_lessac" and default.is_file()
        )
        onnx_url, cfg_url = voice_download_urls(spec["id"])
        voices.append(
            VoiceInfo(
                id=spec["id"],
                label=spec["label"],
                gender=spec["gender"],
                language=spec["language"],
                model_filename=spec["model_filename"],
                download_url=onnx_url,
                config_url=cfg_url,
                available=available,
            )
        )
    return voices


def length_scale_from_speed(speed: str) -> float:
    """Map UI speed labels to Piper length_scale (>1 = slower, audiobook pacing)."""
    mapping = {
        # Calmer than before — closer to long YouTube audiobook narration.
        "slow": 1.55,
        "normal": 1.40,
        "fast": 1.18,
    }
    if speed not in mapping:
        raise ValueError(f"Unsupported speed: {speed}. Use slow, normal, or fast.")
    return mapping[speed]


def word_targets_for_minutes(target_minutes: int, *, language: str = "english") -> tuple[int, int]:
    """Return (min_words, max_words) for a spoken summary.

    User picks a floor (e.g. 8). We aim for floor … floor+2 minutes (e.g. 8–10).
    """
    if target_minutes < 1:
        raise ValueError("target_minutes must be >= 1")
    # Slightly slower than broadcast English — matches Piper length_scale ~1.3.
    wpm = 120 if language == "hindi" else 130
    min_words = target_minutes * wpm
    max_words = (target_minutes + 2) * wpm
    return min_words, max_words


# Re-export for older imports.
from youtube_book_agent.infrastructure.llm.providers import GEMINI_MODEL_CHOICES  # noqa: E402

