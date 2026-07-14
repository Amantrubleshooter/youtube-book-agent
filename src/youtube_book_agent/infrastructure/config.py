"""Application settings loaded from environment / .env (no hardcoded paths)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


def _project_root() -> Path:
    """Return the repository root (two levels above this package file)."""
    return Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Runtime configuration for the YouTube Book Agent.

    Values come from environment variables or a `.env` file at the project root.
    Path fields accept relative paths; they are resolved against the project root.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(default="youtube-book-agent", description="Service name for logs")
    log_level: LogLevel = Field(default="INFO")
    log_json: bool = Field(default=False, description="Emit JSON log lines when true")

    data_dir: Path = Field(default=Path("./data"), description="Jobs, DB, and artifacts root")

    ollama_base_url: str = Field(default="http://127.0.0.1:11434")
    ollama_model: str = Field(default="llama3.2")
    gemini_api_key: str = Field(default="", description="Used when Ollama is unavailable")
    gemini_model: str = Field(default="gemini-2.0-flash")

    # Extra free / paid cloud LLMs (OpenAI-compatible). Leave blank if unused.
    groq_api_key: str = Field(default="", description="Free tier: console.groq.com")
    groq_model: str = Field(default="llama-3.3-70b-versatile")
    openrouter_api_key: str = Field(default="", description="openrouter.ai free models")
    openrouter_model: str = Field(default="meta-llama/llama-3.3-70b-instruct:free")
    xai_api_key: str = Field(default="", description="xAI Grok: console.x.ai")
    xai_model: str = Field(default="grok-3-mini")
    default_llm_provider: str = Field(
        default="auto",
        description="auto | gemini | groq | openrouter | xai | ollama",
    )

    piper_bin: Path = Field(default=Path("piper"), description="Piper executable name or path")
    piper_model_path: Path = Field(default=Path("./models/en_US-lessac-medium.onnx"))
    piper_length_scale: float = Field(
        default=1.25,
        description="Piper speaking rate (>1.0 = slower, clearer for non-native listeners)",
    )

    ffmpeg_path: Path = Field(default=Path("ffmpeg"))
    default_background_path: Path = Field(default=Path("./assets/backgrounds/default.jpg"))

    thumbnail_template: str = Field(default="default")

    youtube_client_secrets_path: Path = Field(default=Path("./secrets/client_secrets.json"))
    youtube_token_path: Path = Field(default=Path("./secrets/youtube_token.json"))
    youtube_privacy_status: str = Field(
        default="private",
        description="YouTube privacy: private | unlisted | public",
    )
    youtube_category_id: str = Field(
        default="27",
        description="YouTube category id (27 = Education)",
    )
    dry_run_upload: bool = Field(
        default=False,
        description="Skip YouTube upload when true (pipeline still runs)",
    )

    @field_validator(
        "data_dir",
        "piper_model_path",
        "default_background_path",
        "youtube_client_secrets_path",
        "youtube_token_path",
        mode="after",
    )
    @classmethod
    def resolve_project_relative_path(cls, value: Path) -> Path:
        """Resolve relative paths against the project root; leave absolute paths as-is."""
        if value.is_absolute():
            return value
        return (_project_root() / value).resolve()

    @field_validator("piper_bin", "ffmpeg_path", mode="after")
    @classmethod
    def resolve_optional_tool_path(cls, value: Path) -> Path:
        """Resolve tool paths only when they look like filesystem paths, not bare commands."""
        # Bare commands (e.g. "ffmpeg", "piper") stay unresolved so PATH lookup works.
        if value.is_absolute():
            return value
        if len(value.parts) == 1:
            return value
        return (_project_root() / value).resolve()

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: object) -> object:
        if isinstance(value, str):
            return value.upper()
        return value

    @property
    def jobs_dir(self) -> Path:
        return self.data_dir / "jobs"

    @property
    def database_path(self) -> Path:
        return self.data_dir / "jobs.db"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    def ensure_runtime_dirs(self) -> None:
        """Create data directories required at runtime (idempotent)."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a process-wide cached Settings instance."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear the settings cache (for tests)."""
    get_settings.cache_clear()
