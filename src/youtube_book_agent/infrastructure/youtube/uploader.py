"""Upload finished videos to YouTube via the Data API v3."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from youtube_book_agent.domain.value_objects import SeoPackage

logger = logging.getLogger(__name__)

YOUTUBE_UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube"


class YouTubeUploadError(Exception):
    """Raised when a YouTube upload fails."""


class YouTubeAuthError(YouTubeUploadError):
    """Raised when OAuth credentials are missing or invalid."""


class YouTubeService(Protocol):
    """Minimal subset of the googleapiclient YouTube service used here."""

    def videos(self) -> Any: ...

    def thumbnails(self) -> Any: ...


YouTubeServiceFactory = Callable[[], YouTubeService]


class YouTubeDataApiUploader:
    """YouTubeUploader adapter with OAuth token persistence and dry-run mode.

    On first real upload, opens a local browser OAuth flow (Installed App) and
    stores the refresh token at ``token_path`` for subsequent runs.
    """

    def __init__(
        self,
        *,
        client_secrets_path: Path,
        token_path: Path,
        dry_run: bool = False,
        category_id: str = "27",
        privacy_status: str = "private",
        service_factory: YouTubeServiceFactory | None = None,
    ) -> None:
        if privacy_status not in {"private", "unlisted", "public"}:
            raise ValueError(
                f"privacy_status must be private|unlisted|public, got {privacy_status!r}"
            )
        self._client_secrets_path = Path(client_secrets_path)
        self._token_path = Path(token_path)
        self._dry_run = dry_run
        self._category_id = category_id
        self._privacy_status = privacy_status
        self._service_factory = service_factory

    def upload(
        self,
        *,
        video_path: Path,
        thumbnail_path: Path,
        seo: SeoPackage,
    ) -> str:
        video = Path(video_path)
        thumb = Path(thumbnail_path)
        self._validate_paths(video=video, thumb=thumb)

        if self._dry_run:
            video_id = _dry_run_video_id(video, seo)
            logger.info(
                "DRY_RUN_UPLOAD enabled — skipping YouTube API (fake id=%s)",
                video_id,
                extra={"stage": "upload_youtube", "job_id": "-"},
            )
            return video_id

        service = self._build_service()
        body = {
            "snippet": {
                "title": seo.title,
                "description": _build_description(seo),
                "tags": list(seo.tags),
                "categoryId": self._category_id,
            },
            "status": {
                "privacyStatus": self._privacy_status,
                "selfDeclaredMadeForKids": False,
            },
        }

        logger.info(
            "Uploading video to YouTube (%s, privacy=%s)",
            video.name,
            self._privacy_status,
            extra={"stage": "upload_youtube", "job_id": "-"},
        )

        try:
            from googleapiclient.http import MediaFileUpload
        except ImportError as exc:
            raise YouTubeUploadError(
                "google-api-python-client is required for YouTube uploads"
            ) from exc

        media = MediaFileUpload(str(video), mimetype=_video_mime(video), resumable=True)
        try:
            request = service.videos().insert(part="snippet,status", body=body, media_body=media)
            response = _execute_resumable(request)
        except YouTubeUploadError:
            raise
        except Exception as exc:  # noqa: BLE001 - google client raises varied types
            raise YouTubeUploadError(f"YouTube video upload failed: {exc}") from exc

        video_id = response.get("id") if isinstance(response, dict) else None
        if not video_id:
            raise YouTubeUploadError("YouTube upload succeeded but returned no video id")

        try:
            thumb_media = MediaFileUpload(str(thumb), mimetype=_image_mime(thumb))
            service.thumbnails().set(videoId=video_id, media_body=thumb_media).execute()
        except Exception as exc:  # noqa: BLE001
            # Common on new channels: custom thumbnails require phone verification.
            # Video upload already succeeded — do not fail the whole job.
            logger.warning(
                "Video uploaded (id=%s) but custom thumbnail was skipped: %s. "
                "Verify your channel phone number in YouTube Studio, then upload "
                "thumbnail.png manually if needed.",
                video_id,
                exc,
                extra={"stage": "upload_youtube", "job_id": "-"},
            )
        else:
            logger.info(
                "Custom thumbnail set for video_id=%s",
                video_id,
                extra={"stage": "upload_youtube", "job_id": "-"},
            )

        logger.info(
            "YouTube upload complete: video_id=%s",
            video_id,
            extra={"stage": "upload_youtube", "job_id": "-"},
        )
        return str(video_id)

    def _validate_paths(self, *, video: Path, thumb: Path) -> None:
        if not video.is_file():
            raise YouTubeUploadError(f"Video file not found: {video}")
        if video.suffix.lower() not in {".mp4", ".mov", ".avi", ".mkv"}:
            raise ValueError(f"Unsupported video type: {video.suffix}")
        if not thumb.is_file():
            raise YouTubeUploadError(f"Thumbnail file not found: {thumb}")
        if thumb.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise ValueError(f"Unsupported thumbnail type: {thumb.suffix}")

    def _build_service(self) -> YouTubeService:
        if self._service_factory is not None:
            return self._service_factory()
        credentials = self._load_credentials()
        try:
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise YouTubeUploadError(
                "google-api-python-client is required for YouTube uploads"
            ) from exc
        return build("youtube", "v3", credentials=credentials, cache_discovery=False)

    def _load_credentials(self) -> Any:
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from google_auth_oauthlib.flow import InstalledAppFlow
        except ImportError as exc:
            raise YouTubeUploadError(
                "google-auth-oauthlib and google-auth are required for YouTube uploads"
            ) from exc

        if not self._client_secrets_path.is_file():
            raise YouTubeAuthError(
                f"YouTube client secrets not found: {self._client_secrets_path}. "
                "Download OAuth client JSON from Google Cloud Console and set "
                "YOUTUBE_CLIENT_SECRETS_PATH."
            )

        creds: Any = None
        if self._token_path.is_file():
            creds = Credentials.from_authorized_user_file(
                str(self._token_path), [YOUTUBE_UPLOAD_SCOPE]
            )

        if creds and creds.valid:
            return creds

        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception as exc:  # noqa: BLE001
                raise YouTubeAuthError(f"Failed to refresh YouTube OAuth token: {exc}") from exc
        else:
            try:
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(self._client_secrets_path),
                    [YOUTUBE_UPLOAD_SCOPE],
                )
                creds = flow.run_local_server(port=0)
            except Exception as exc:  # noqa: BLE001
                raise YouTubeAuthError(f"YouTube OAuth flow failed: {exc}") from exc

        self._token_path.parent.mkdir(parents=True, exist_ok=True)
        self._token_path.write_text(creds.to_json(), encoding="utf-8")
        return creds


def _build_description(seo: SeoPackage) -> str:
    description = seo.description.strip()
    if seo.hashtags:
        line = " ".join(f"#{tag}" for tag in seo.hashtags)
        description = f"{description}\n\n{line}"
    return description


def _dry_run_video_id(video: Path, seo: SeoPackage) -> str:
    digest = hashlib.sha1(f"{video.resolve()}|{seo.title}".encode("utf-8")).hexdigest()[:12]
    return f"dryrun_{digest}"


def _video_mime(path: Path) -> str:
    return {
        ".mp4": "video/mp4",
        ".mov": "video/quicktime",
        ".avi": "video/x-msvideo",
        ".mkv": "video/x-matroska",
    }.get(path.suffix.lower(), "application/octet-stream")


def _image_mime(path: Path) -> str:
    return {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }.get(path.suffix.lower(), "application/octet-stream")


def _execute_resumable(request: Any) -> dict[str, Any]:
    """Execute a resumable media upload request to completion."""
    response = None
    while response is None:
        try:
            _status, response = request.next_chunk()
        except Exception as exc:  # noqa: BLE001
            raise YouTubeUploadError(f"YouTube resumable upload failed: {exc}") from exc
    if not isinstance(response, dict):
        raise YouTubeUploadError("Unexpected YouTube upload response type")
    return response
