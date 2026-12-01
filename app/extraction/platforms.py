"""Which platform a link is for. Stdlib only, so pages can use it without loading yt-dlp."""

from __future__ import annotations

import re
from urllib.parse import urlparse

SOCIAL_PLATFORMS = {"tiktok", "instagram", "youtube"}

# Share text: one line around one social link, e.g. TikTok's "Copy link" (design 6.2.2).
MAX_SHARE_TEXT = 200
_LINK = re.compile(r"https?://\S+", re.IGNORECASE)
_TRAILING = ".,)!"

_PLATFORM_HOSTS = {
    "tiktok": ("tiktok.com",),
    "instagram": ("instagram.com",),
    "youtube": ("youtube.com", "youtu.be"),
}


def platform_hosts() -> dict[str, list[str]]:
    """Each social platform's domains, as `detect_platform` matches them (a copy)."""
    return {platform: list(domains) for platform, domains in _PLATFORM_HOSTS.items()}


def detect_platform(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    for platform, domains in _PLATFORM_HOSTS.items():
        if any(host == d or host.endswith("." + d) for d in domains):
            return platform
    return "web"


_TIKTOK_PHOTO = re.compile(r"/(@[\w.-]+)/photo/(\d+)/?$")
_TIKTOK_SHORT_HOSTS = {"vm.tiktok.com", "vt.tiktok.com"}


def tiktok_photo_as_video(url: str) -> str | None:
    """A TikTok photo post (slideshow) link as its /video/ link, else None.

    yt-dlp has no extractor for /photo/ links, but the same post opens as
    /video/<id>, which gives the caption.
    """
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host not in ("tiktok.com", "www.tiktok.com", "m.tiktok.com"):
        return None
    match = _TIKTOK_PHOTO.search(parsed.path)
    if not match:
        return None
    return f"https://www.tiktok.com/{match.group(1)}/video/{match.group(2)}"


def is_tiktok_short_link(url: str) -> bool:
    """vm./vt.tiktok.com/… or tiktok.com/t/…: a redirect to the real post."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in _TIKTOK_SHORT_HOSTS:
        return True
    return host in ("tiktok.com", "www.tiktok.com") and parsed.path.startswith("/t/")


def is_url(text: str) -> bool:
    parsed = urlparse(text.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.hostname) and " " not in text.strip()


def shared_link(text: str) -> str | None:
    """The social link inside short share text, or None if it should be read as text.

    "Check out @chef's video! https://vm.tiktok.com/ZMabc/" -> the link. Only when the
    text is one line, has exactly one http(s) link, the link is on a social platform,
    and the rest is at most MAX_SHARE_TEXT characters (design 6.2.2).
    """
    text = text.strip()
    if "\n" in text:
        return None
    links = _LINK.findall(text)
    if len(links) != 1:
        return None
    link = links[0].rstrip(_TRAILING)
    rest = text.replace(links[0], " ").strip()
    if len(rest) > MAX_SHARE_TEXT or not is_url(link):
        return None
    return link if detect_platform(link) in SOCIAL_PLATFORMS else None
