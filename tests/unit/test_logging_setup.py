"""Unit tests for logging setup."""

from __future__ import annotations

import json
import logging

from youtube_book_agent.infrastructure.logging_setup import get_logger, setup_logging


def test_setup_logging_text_format_includes_context(capsys: pytest.CaptureFixture[str]) -> None:
    setup_logging(level="INFO", json_logs=False)
    logger = get_logger("test.logging")
    logger.info("hello pipeline", extra={"job_id": "job-1", "stage": "config"})
    captured = capsys.readouterr()
    assert "hello pipeline" in captured.err
    assert "job=job-1" in captured.err
    assert "stage=config" in captured.err


def test_setup_logging_json_format(capsys: pytest.CaptureFixture[str]) -> None:
    setup_logging(level="INFO", json_logs=True)
    logger = get_logger("test.logging.json")
    logger.info("json message", extra={"job_id": "job-2", "stage": "init"})
    err = capsys.readouterr().err.strip()
    payload = json.loads(err)
    assert payload["message"] == "json message"
    assert payload["job_id"] == "job-2"
    assert payload["stage"] == "init"
    assert payload["level"] == "INFO"


def test_setup_logging_replaces_handlers_not_duplicates() -> None:
    setup_logging(level="INFO", json_logs=False)
    setup_logging(level="DEBUG", json_logs=False)
    root = logging.getLogger()
    assert len(root.handlers) == 1
    assert root.level == logging.DEBUG
