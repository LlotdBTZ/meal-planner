"""Fetch social posts with yt-dlp: caption metadata, audio, video, and thumbnails."""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx2
import yt_dlp
from yt_dlp.utils import DownloadError

from app.extraction.platforms import (
    SOCIAL_PLATFORMS,
    detect_platform,
    is_tiktok_short_link,
    is_url,
    tiktok_photo_as_video,
)
from app.extraction.schema import ExtractionError
from app.extraction.web import read_capped

__all__ = ["SOCIAL_PLATFORMS", "PostFetcher", "PostMetadata", "detect_platform", "is_url"]

log = logging.getLogger(__name__)

MAX_THUMBNAIL_BYTES = 5 * 1024 * 1024
MAX_VIDEO_BYTES = 100 * 1024 * 1024  # recipe clips at 720p are far smaller
MAX_SHORT_LINK_HOPS = 3
MAX_PHOTOS = 20  # like video frames: ~900 input tokens each once shrunk
MAX_PHOTO_BYTES = 10 * 1024 * 1024  # TikTok's are ~2 MB at 2160x2880
MAX_PAGE_BYTES = 5 * 1024 * 1024
# Only TikTok's own image servers: the page is internet data and must not be able to
# point the Pi anywhere else.
TIKTOK_IMAGE_HOST_SUFFIXES = (".tiktokcdn.com", ".tiktokcdn-us.com", ".tiktokcdn-eu.com")
# TikTok's post page carries its data (incl. a slideshow's images) only for a desktop
# browser; the mobile page doesn't.
DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
_PAGE_DATA = re.compile(
    r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', re.DOTALL
)
# TikTok answers short links with the post's address only for browser-like clients.
BROWSER_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15"
_IMAGE_EXTENSIONS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}


@dataclass
class PostMetadata:
    url: str
    platform: str
    title: str = ""
    description: str = ""
    uploader: str = ""
    thumbnail_url: str | None = None

    @property
    def caption(self) -> str:
        parts = [self.title, self.description]
        # TikTok often repeats the description as the title
        unique = [p.strip() for i, p in enumerate(parts) if p and p.strip() not in parts[:i]]
        return "\n\n".join(unique)


def friendly_download_error(err: Exception) -> ExtractionError:
    msg = str(err).lower()
    if any(w in msg for w in ("login", "private", "cookies", "sign in", "age")):
        return ExtractionError(
            "This post needs a login (it may be private). "
            "Paste the caption instead, or set up Instagram cookies (see README)."
        )
    if "unsupported url" in msg:
        return ExtractionError("That link isn't supported. Paste the recipe text instead.")
    if any(w in msg for w in ("404", "not found", "unavailable", "removed")):
        return ExtractionError("That post couldn't be found. It may have been removed.")
    return ExtractionError("Couldn't fetch that post. Try again, or paste the caption instead.")


def _is_tiktok_image(url: object) -> bool:
    if not isinstance(url, str):
        return False
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and host.endswith(TIKTOK_IMAGE_HOST_SUFFIXES)


YdlFactory = Callable[[dict[str, Any]], Any]


class PostFetcher:
    def __init__(
        self,
        cookies: Path | None = None,
        ydl_factory: YdlFactory = yt_dlp.YoutubeDL,
        http: httpx2.Client | None = None,
    ) -> None:
        self.cookies = cookies
        self.ydl_factory = ydl_factory
        self.http = http or httpx2.Client(timeout=20.0, follow_redirects=True)

    def _options(self, **extra: Any) -> dict[str, Any]:
        opts: dict[str, Any] = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "socket_timeout": 30,
            **extra,
        }
        if self.cookies:
            opts["cookiefile"] = str(self.cookies)
        return opts

    def photo_post_as_video(self, url: str) -> str | None:
        """If `url` is (or a TikTok short link redirects to) a TikTok photo post,
        the /video/ link yt-dlp can read; else None.

        Short links are resolved by reading their redirects (HEAD, not followed);
        any problem leaves the link to yt-dlp as before.
        """
        target = url
        for _ in range(MAX_SHORT_LINK_HOPS):
            if not is_tiktok_short_link(target):
                break
            try:
                resp = self.http.head(
                    target, follow_redirects=False, headers={"User-Agent": BROWSER_UA}
                )
            except httpx2.HTTPError:
                return None
            location = resp.headers.get("location")
            if not resp.is_redirect or not location:
                return None
            target = urljoin(target, location)
        return tiktok_photo_as_video(target)

    def download_photo_post_images(self, url: str, dest_dir: Path) -> list[Path]:
        """Download a TikTok photo post's slideshow, in order, from its /video/ page.

        yt-dlp ignores photos, but the page embeds the post's data, including each
        image's addresses. Returns [] on any problem (no data, a changed page layout,
        no network), so the caller can say the photos couldn't be read.
        """
        image_urls = self._photo_post_image_urls(url)
        dest_dir.mkdir(parents=True, exist_ok=True)
        paths: list[Path] = []
        for candidates in image_urls[:MAX_PHOTOS]:
            body = self._download_photo(candidates)
            if body is None:
                continue
            path = dest_dir / f"photo-{len(paths) + 1:03d}.jpg"
            path.write_bytes(body)
            paths.append(path)
        return paths

    def _photo_post_image_urls(self, url: str) -> list[list[str]]:
        """Each slideshow image's candidate addresses, from the post page's data."""
        try:
            # No redirects: they'd lead outside the address we checked (any 3xx fails).
            with self.http.stream(
                "GET", url, headers={"User-Agent": DESKTOP_UA}, follow_redirects=False
            ) as resp:
                if resp.status_code != 200:
                    return []
                body = read_capped(resp, MAX_PAGE_BYTES)
        except httpx2.HTTPError:
            log.warning("Couldn't load the photo post page %s", url, exc_info=True)
            return []
        match = _PAGE_DATA.search(body.decode("utf-8", errors="replace")) if body else None
        if not match:
            return []
        try:
            data = json.loads(match.group(1))
            item = data["__DEFAULT_SCOPE__"]["webapp.video-detail"]["itemInfo"]["itemStruct"]
            images = item["imagePost"]["images"]
            return [list(image["imageURL"]["urlList"]) for image in images]
        except (ValueError, KeyError, TypeError):
            log.warning("The photo post page %s had no readable photo list", url)
            return []

    def _download_photo(self, candidates: list[str]) -> bytes | None:
        """The first of an image's addresses that is a TikTok image server and works."""
        for image_url in candidates:
            if not _is_tiktok_image(image_url):
                continue
            try:
                # No redirects: the allowlist check applies to this exact address only.
                with self.http.stream("GET", image_url, follow_redirects=False) as resp:
                    content_type = resp.headers.get("content-type", "").split(";")[0].strip()
                    if resp.status_code != 200 or not content_type.startswith("image/"):
                        continue
                    body = read_capped(resp, MAX_PHOTO_BYTES)
            except httpx2.HTTPError:
                continue
            if body:
                return body
        return None

    def get_metadata(self, url: str) -> PostMetadata:
        try:
            with self.ydl_factory(self._options(skip_download=True)) as ydl:
                info = ydl.extract_info(url, download=False)
        except DownloadError as e:
            raise friendly_download_error(e) from e
        if info.get("_type") == "playlist" and info.get("entries"):
            info = next(iter(info["entries"]))
        return PostMetadata(
            url=url,
            platform=detect_platform(url),
            title=info.get("title") or "",
            description=info.get("description") or "",
            uploader=info.get("uploader") or "",
            thumbnail_url=info.get("thumbnail"),
        )

    def download_audio(self, url: str, dest_dir: Path) -> Path:
        """Download the smallest usable audio (or video, if no audio-only stream)."""
        dest_dir.mkdir(parents=True, exist_ok=True)
        opts = self._options(
            format="bestaudio[filesize<25M]/bestaudio/worst[ext=mp4]/worst",
            outtmpl=str(dest_dir / "audio.%(ext)s"),
        )
        try:
            with self.ydl_factory(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                path = Path(ydl.prepare_filename(info))
        except DownloadError as e:
            raise friendly_download_error(e) from e
        if not path.is_file():
            raise ExtractionError("Couldn't download the video's audio.")
        return path

    def download_video(self, url: str, dest_dir: Path) -> tuple[Path, float | None]:
        """Download a small copy of the video (for its on-screen text).

        Returns the file and the video's length in seconds, if known.
        """
        dest_dir.mkdir(parents=True, exist_ok=True)
        opts = self._options(
            # Single-file formats only, so yt-dlp never needs ffmpeg to merge.
            format="b[height<=720]/bv*[height<=720]/w",
            max_filesize=MAX_VIDEO_BYTES,
            outtmpl=str(dest_dir / "video.%(ext)s"),
        )
        try:
            with self.ydl_factory(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                path = Path(ydl.prepare_filename(info))
        except DownloadError as e:
            raise friendly_download_error(e) from e
        if not path.is_file():
            raise ExtractionError("Couldn't download the video. Paste the ingredients instead.")
        duration = info.get("duration")
        return path, float(duration) if duration else None

    def save_thumbnail(self, image_url: str, dest_dir: Path) -> str | None:
        """Save an image locally (CDN links expire). Returns the filename, or None.

        A photo is a nice-to-have: any problem with it means no photo, never a failed
        recipe (it's saved after Claude has already read the recipe).
        """
        if not isinstance(image_url, str) or not image_url.lower().startswith(
            ("http://", "https://")
        ):
            return None
        try:
            with self.http.stream("GET", image_url) as resp:
                content_type = resp.headers.get("content-type", "").split(";")[0].strip()
                ext = _IMAGE_EXTENSIONS.get(content_type)
                if resp.status_code != 200 or not ext:
                    return None
                body = read_capped(resp, MAX_THUMBNAIL_BYTES)
        except Exception:  # HTTPError, InvalidURL, …: no photo, but say why in the log
            log.warning("Couldn't save the thumbnail %s", image_url, exc_info=True)
            return None
        if body is None:
            return None
        dest_dir.mkdir(parents=True, exist_ok=True)
        name = f"{uuid.uuid4().hex}{ext}"
        (dest_dir / name).write_bytes(body)
        return name
