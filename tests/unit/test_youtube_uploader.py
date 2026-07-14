"""Unit tests for YouTubeDataApiUploader."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from youtube_book_agent.domain.ports import YouTubeUploader
from youtube_book_agent.domain.value_objects import SeoPackage
from youtube_book_agent.infrastructure.youtube import (
    YouTubeDataApiUploader,
    YouTubeUploadError,
)


def _seo() -> SeoPackage:
    return SeoPackage(
        title="Atomic Habits Summary",
        description="A practical book summary.",
        tags=("atomic habits", "book summary"),
        hashtags=("AtomicHabits", "BookSummary"),
    )


def _touch(path: Path, data: bytes = b"data") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


class _FakeInsertRequest:
    def __init__(self, video_id: str = "abc123") -> None:
        self._video_id = video_id
        self._done = False

    def next_chunk(self) -> tuple[None, dict[str, Any]]:
        self._done = True
        return None, {"id": self._video_id}


class _FakeVideos:
    def __init__(self) -> None:
        self.last_body: dict[str, Any] | None = None

    def insert(self, *, part: str, body: dict[str, Any], media_body: Any) -> _FakeInsertRequest:
        self.last_body = body
        assert "snippet,status" == part
        assert media_body is not None
        return _FakeInsertRequest("yt_video_1")


class _FakeThumbnails:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def set(self, *, videoId: str, media_body: Any) -> Any:
        self.calls.append(videoId)

        class _Exec:
            def execute(self_inner) -> dict[str, Any]:
                return {"items": [{"videoId": videoId}]}

        return _Exec()


class _FakeYouTubeService:
    def __init__(self) -> None:
        self.videos_api = _FakeVideos()
        self.thumbnails_api = _FakeThumbnails()

    def videos(self) -> _FakeVideos:
        return self.videos_api

    def thumbnails(self) -> _FakeThumbnails:
        return self.thumbnails_api


def test_satisfies_protocol(tmp_path: Path) -> None:
    uploader = YouTubeDataApiUploader(
        client_secrets_path=tmp_path / "secrets.json",
        token_path=tmp_path / "token.json",
        dry_run=True,
    )
    assert isinstance(uploader, YouTubeUploader)


def test_dry_run_returns_fake_id(tmp_path: Path) -> None:
    video = _touch(tmp_path / "v.mp4")
    thumb = _touch(tmp_path / "t.png")
    uploader = YouTubeDataApiUploader(
        client_secrets_path=tmp_path / "missing.json",
        token_path=tmp_path / "token.json",
        dry_run=True,
    )
    video_id = uploader.upload(video_path=video, thumbnail_path=thumb, seo=_seo())
    assert video_id.startswith("dryrun_")


def test_upload_with_mocked_service(tmp_path: Path) -> None:
    video = _touch(tmp_path / "v.mp4")
    thumb = _touch(tmp_path / "t.png")
    service = _FakeYouTubeService()
    uploader = YouTubeDataApiUploader(
        client_secrets_path=tmp_path / "secrets.json",
        token_path=tmp_path / "token.json",
        dry_run=False,
        privacy_status="unlisted",
        service_factory=lambda: service,
    )
    video_id = uploader.upload(video_path=video, thumbnail_path=thumb, seo=_seo())
    assert video_id == "yt_video_1"
    assert service.videos_api.last_body is not None
    assert service.videos_api.last_body["status"]["privacyStatus"] == "unlisted"
    assert "#AtomicHabits" in service.videos_api.last_body["snippet"]["description"]
    assert service.thumbnails_api.calls == ["yt_video_1"]


def test_thumbnail_failure_still_returns_video_id(tmp_path: Path) -> None:
    class _ThumbFailService(_FakeYouTubeService):
        def thumbnails(self) -> Any:
            class _Boom:
                def set(self, *, videoId: str, media_body: Any) -> Any:
                    class _Exec:
                        def execute(self_inner) -> dict[str, Any]:
                            raise RuntimeError("thumbnail forbidden")

                    return _Exec()

            return _Boom()

    video = _touch(tmp_path / "v.mp4")
    thumb = _touch(tmp_path / "t.png")
    service = _ThumbFailService()
    uploader = YouTubeDataApiUploader(
        client_secrets_path=tmp_path / "secrets.json",
        token_path=tmp_path / "token.json",
        dry_run=False,
        service_factory=lambda: service,
    )
    video_id = uploader.upload(video_path=video, thumbnail_path=thumb, seo=_seo())
    assert video_id == "yt_video_1"


def test_missing_video_raises(tmp_path: Path) -> None:
    uploader = YouTubeDataApiUploader(
        client_secrets_path=tmp_path / "s.json",
        token_path=tmp_path / "t.json",
        dry_run=True,
    )
    with pytest.raises(YouTubeUploadError, match="Video file"):
        uploader.upload(
            video_path=tmp_path / "missing.mp4",
            thumbnail_path=_touch(tmp_path / "t.png"),
            seo=_seo(),
        )


def test_invalid_privacy_raises(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="privacy_status"):
        YouTubeDataApiUploader(
            client_secrets_path=tmp_path / "s.json",
            token_path=tmp_path / "t.json",
            privacy_status="friends-only",
        )


def test_unsupported_video_extension(tmp_path: Path) -> None:
    uploader = YouTubeDataApiUploader(
        client_secrets_path=tmp_path / "s.json",
        token_path=tmp_path / "t.json",
        dry_run=True,
    )
    with pytest.raises(ValueError, match="video type"):
        uploader.upload(
            video_path=_touch(tmp_path / "v.txt"),
            thumbnail_path=_touch(tmp_path / "t.png"),
            seo=_seo(),
        )
