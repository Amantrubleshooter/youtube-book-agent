"""Unit tests for domain enums and pipeline ordering."""

from __future__ import annotations

import pytest

from youtube_book_agent.domain.enums import PIPELINE_ORDER, Stage, next_stage


def test_pipeline_order_covers_all_stages_exactly_once() -> None:
    assert len(PIPELINE_ORDER) == len(set(PIPELINE_ORDER))
    assert set(PIPELINE_ORDER) == set(Stage)


def test_next_stage_from_none_is_first() -> None:
    assert next_stage(None) == PIPELINE_ORDER[0]


def test_next_stage_advances_and_ends() -> None:
    assert next_stage(Stage.RESOLVE_SOURCE) == Stage.EXTRACT_PDF
    assert next_stage(Stage.UPLOAD_YOUTUBE) is None


def test_next_stage_rejects_unknown(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="Unknown stage"):
        # Simulate a value that is not in PIPELINE_ORDER.
        next_stage("not_a_real_stage")  # type: ignore[arg-type]
