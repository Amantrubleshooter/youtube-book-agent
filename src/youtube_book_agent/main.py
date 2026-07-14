"""Composition root / CLI entry point."""

from __future__ import annotations

from youtube_book_agent.interfaces.cli import main

__all__ = ["main"]


if __name__ == "__main__":
    raise SystemExit(main())
