"""Unit tests for Settings / configuration loading."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from youtube_book_agent.infrastructure.config import Settings, get_settings, reset_settings_cache


@pytest.fixture(autouse=True)
def _clear_settings_cache() -> None:
    reset_settings_cache()
    yield
    reset_settings_cache()


def test_default_settings_resolve_data_dir_under_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DATA_DIR", raising=False)
    settings = Settings(_env_file=None)
    assert settings.data_dir.is_absolute()
    assert settings.data_dir.name == "data"
    assert settings.database_path == settings.data_dir / "jobs.db"
    assert settings.jobs_dir == settings.data_dir / "jobs"


def test_env_overrides_log_level_and_dry_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "debug")
    monkeypatch.setenv("DRY_RUN_UPLOAD", "true")
    monkeypatch.setenv("APP_NAME", "test-agent")
    settings = Settings(_env_file=None)
    assert settings.log_level == "DEBUG"
    assert settings.dry_run_upload is True
    assert settings.app_name == "test-agent"


def test_absolute_data_dir_is_preserved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    absolute = tmp_path / "custom-data"
    monkeypatch.setenv("DATA_DIR", str(absolute))
    settings = Settings(_env_file=None)
    assert settings.data_dir == absolute.resolve()


def test_bare_ffmpeg_command_not_forced_absolute(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FFMPEG_PATH", "ffmpeg")
    settings = Settings(_env_file=None)
    assert settings.ffmpeg_path == Path("ffmpeg")


def test_ensure_runtime_dirs_creates_structure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data = tmp_path / "runtime"
    monkeypatch.setenv("DATA_DIR", str(data))
    settings = Settings(_env_file=None)
    settings.ensure_runtime_dirs()
    assert data.is_dir()
    assert (data / "jobs").is_dir()
    assert (data / "logs").is_dir()


def test_get_settings_is_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_NAME", "cached-agent")
    first = get_settings()
    monkeypatch.setenv("APP_NAME", "other-agent")
    second = get_settings()
    assert first is second
    assert first.app_name == "cached-agent"
