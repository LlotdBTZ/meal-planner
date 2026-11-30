"""Which platform a link is for. Stdlib only, so pages can use it without loading yt-dlp."""

from __future__ import annotations

from urllib.parse import urlparse

SOCIAL_PLATFORMS = {"tiktok", "instagram", "youtube"}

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


def is_url(text: str) -> bool:
    parsed = urlparse(text.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.hostname) and " " not in text.strip()
