"""CLI smoke tests (parser + status with temp settings)."""

from __future__ import annotations

from pathlib import Path

import pytest

from youtube_book_agent.interfaces.cli import build_parser, main
from youtube_book_agent.infrastructure.config import reset_settings_cache


def test_parser_requires_source() -> None:
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["run"])


def test_parser_run_title() -> None:
    parser = build_parser()
    args = parser.parse_args(["run", "--title", "Atomic Habits", "--dry-run"])
    assert args.command == "run"
    assert args.title == "Atomic Habits"
    assert args.dry_run is True


def test_status_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    reset_settings_cache()
    code = main(["status"])
    assert code == 0
    assert "No jobs found" in capsys.readouterr().out
