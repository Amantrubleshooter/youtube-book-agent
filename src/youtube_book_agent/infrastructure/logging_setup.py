"""Centralized logging configuration for the application."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any


class _JsonFormatter(logging.Formatter):
    """Minimal JSON log formatter suitable for production log aggregation."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        job_id = getattr(record, "job_id", None)
        if job_id is not None:
            payload["job_id"] = job_id
        stage = getattr(record, "stage", None)
        if stage is not None:
            payload["stage"] = stage
        return json.dumps(payload, ensure_ascii=False)


class _ContextFilter(logging.Filter):
    """Ensure optional context attributes always exist on log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "job_id"):
            record.job_id = "-"  # type: ignore[attr-defined]
        if not hasattr(record, "stage"):
            record.stage = "-"  # type: ignore[attr-defined]
        return True


def setup_logging(*, level: str = "INFO", json_logs: bool = False) -> None:
    """Configure root logging once for the process.

    Safe to call multiple times: existing handlers on the root logger are replaced
    so tests and CLI re-entry do not duplicate output.
    """
    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(level.upper())

    handler = logging.StreamHandler(sys.stderr)
    handler.addFilter(_ContextFilter())

    if json_logs:
        handler.setFormatter(_JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter(
                fmt=(
                    "%(asctime)s | %(levelname)-8s | %(name)s | "
                    "job=%(job_id)s stage=%(stage)s | %(message)s"
                ),
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )

    root.addHandler(handler)

    # Keep third-party noise down unless debugging.
    if root.level > logging.DEBUG:
        logging.getLogger("urllib3").setLevel(logging.WARNING)
        logging.getLogger("httpx").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Return a named logger (call after setup_logging in the composition root)."""
    return logging.getLogger(name)
