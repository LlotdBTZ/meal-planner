import subprocess
import sys
from pathlib import Path

import httpx2
import pytest
from yt_dlp.utils import DownloadError

from app.extraction import fetch
from app.extraction.fetch import PostFetcher, PostMetadata, detect_platform, is_url
from app.extraction.platforms import (
    is_tiktok_short_link,
    platform_hosts,
    shared_link,
    tiktok_photo_as_video,
)
from app.extraction.schema import ExtractionError


@pytest.mark.parametrize(
    "url, platform",
    [
        ("https://www.tiktok.com/@chef/video/123", "tiktok"),
        ("https://vm.tiktok.com/ZMabc/", "tiktok"),
        ("https://www.instagram.com/reel/Cabc/", "instagram"),
        ("https://youtu.be/abc", "youtube"),
        ("https://www.youtube.com/shorts/abc", "youtube"),
        ("https://www.seriouseats.com/birria", "web"),
        ("https://nottiktok.com/x", "web"),
    ],
)
def test_detect_platform(url, platform):
    assert detect_platform(url) == platform


@pytest.mark.parametrize(
    "text, expected",
    [
        ("https://x.com/a", True),
        ("  http://x.com  ", True),
        ("2 cups rice", False),
        ("ftp://x.com", False),
        ("https://x.com/a and more text", False),
    ],
)
def test_is_url(text, expected):
    assert is_url(text) is expected


@pytest.mark.parametrize(
    "text, link",
    [
        # share text around one social link: the link (design 6.2.2)
        (
            "Check out @chef's video! #birria https://vm.tiktok.com/ZMabc/",
            "https://vm.tiktok.com/ZMabc/",
        ),
        (
            "https://www.instagram.com/reel/Cabc/?igsh=x1 so good",
            "https://www.instagram.com/reel/Cabc/?igsh=x1",
        ),
        ("Watch this: https://youtu.be/abc.", "https://youtu.be/abc"),
        ("(https://www.tiktok.com/@a/video/1)!", "https://www.tiktok.com/@a/video/1"),
        ("  HTTPS://VM.TIKTOK.COM/ZMabc/ wow  ", "HTTPS://VM.TIKTOK.COM/ZMabc/"),
        ("https://www.tiktok.com/@a/video/1", "https://www.tiktok.com/@a/video/1"),
        ("x" * 199 + " https://youtu.be/abc", "https://youtu.be/abc"),
        # everything else stays recipe text
        ("x" * 201 + " https://youtu.be/abc", None),
        ("1 lb shrimp\n2 cloves garlic\nhttps://www.tiktok.com/@chef/video/1", None),
        ("Two: https://youtu.be/a https://youtu.be/b", None),
        ("Birria! https://www.seriouseats.com/birria", None),
        ("2 cups rice", None),
        ("see ftp://tiktok.com/x", None),
        ("", None),
    ],
)
def test_shared_link(text, link):
    assert shared_link(text) == link


def test_platform_hosts_match_detect_platform():
    hosts = platform_hosts()
    assert set(hosts) == {"tiktok", "instagram", "youtube"}
    for platform, domains in hosts.items():
        for domain in domains:
            assert detect_platform(f"https://{domain}/x") == platform
            assert detect_platform(f"https://www.{domain}/x") == platform


def test_web_app_does_not_load_yt_dlp():
    # yt-dlp is loaded only when the first job runs (main.py); pages must not import it
    code = "import sys, app.main; sys.exit('yt_dlp' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


def test_platform_hosts_is_a_copy():
    platform_hosts()["tiktok"].append("evil.example")
    assert "evil.example" not in platform_hosts()["tiktok"]


def test_caption_dedupes_title_and_description():
    m = PostMetadata(url="u", platform="tiktok", title="Tacos!", description="Tacos!")
    assert m.caption == "Tacos!"
    m = PostMetadata(url="u", platform="tiktok", title="Tacos", description="2 lb beef")
    assert m.caption == "Tacos\n\n2 lb beef"


class FakeYDL:
    """Stands in for yt_dlp.YoutubeDL."""

    instances: list["FakeYDL"] = []

    def __init__(self, opts, info=None, error=None, write_file=True):
        self.opts, self.info, self.error, self.write_file = opts, info, error, write_file
        FakeYDL.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download):
        if self.error:
            raise self.error
        if download and self.write_file:
            Path(self.prepare_filename(self.info)).write_bytes(b"audio")
        return self.info

    def prepare_filename(self, info):
        return self.opts["outtmpl"].replace("%(ext)s", info["ext"])


def factory(**kw):
    return lambda opts: FakeYDL(opts, **kw)


INFO = {
    "title": "Garlic shrimp",
    "description": "1 lb shrimp\n4 cloves garlic",
    "uploader": "chef",
    "thumbnail": "https://cdn/x.jpg",
    "ext": "m4a",
}


def test_get_metadata():
    f = PostFetcher(ydl_factory=factory(info=INFO))
    m = f.get_metadata("https://www.tiktok.com/@c/video/1")
    assert (m.platform, m.title, m.uploader, m.thumbnail_url) == (
        "tiktok",
        "Garlic shrimp",
        "chef",
        "https://cdn/x.jpg",
    )
    assert "4 cloves garlic" in m.caption
    assert FakeYDL.instances[-1].opts["skip_download"] is True


def test_metadata_takes_first_playlist_entry():
    info = {"_type": "playlist", "entries": [INFO]}
    m = PostFetcher(ydl_factory=factory(info=info)).get_metadata("https://instagram.com/p/x")
    assert m.title == "Garlic shrimp"


def test_cookies_passed_when_configured(tmp_path):
    PostFetcher(cookies=tmp_path / "c.txt", ydl_factory=factory(info=INFO)).get_metadata("u")
    assert FakeYDL.instances[-1].opts["cookiefile"] == str(tmp_path / "c.txt")
    PostFetcher(ydl_factory=factory(info=INFO)).get_metadata("u")
    assert "cookiefile" not in FakeYDL.instances[-1].opts


@pytest.mark.parametrize(
    "message, expected",
    [
        ("This content is only available for registered users. Use --cookies", "login"),
        ("Private video", "login"),
        ("Unsupported URL: https://x", "isn't supported"),
        ("HTTP Error 404: Not Found", "couldn't be found"),
        ("something odd", "Couldn't fetch"),
    ],
)
def test_download_errors_are_friendly(message, expected):
    f = PostFetcher(ydl_factory=factory(error=DownloadError(message)))
    with pytest.raises(ExtractionError, match=expected):
        f.get_metadata("u")


def test_download_audio(tmp_path):
    f = PostFetcher(ydl_factory=factory(info=INFO))
    path = f.download_audio("u", tmp_path / "work")
    assert path == tmp_path / "work" / "audio.m4a"
    assert path.read_bytes() == b"audio"
    assert "bestaudio" in FakeYDL.instances[-1].opts["format"]


def test_download_audio_missing_file(tmp_path):
    f = PostFetcher(ydl_factory=factory(info=INFO, write_file=False))
    with pytest.raises(ExtractionError, match="audio"):
        f.download_audio("u", tmp_path)


def test_download_video_is_small_and_reports_duration(tmp_path):
    f = PostFetcher(ydl_factory=factory(info={**INFO, "ext": "mp4", "duration": 42.5}))
    path, duration = f.download_video("u", tmp_path / "work")
    assert path == tmp_path / "work" / "video.mp4" and path.is_file()
    assert duration == 42.5
    opts = FakeYDL.instances[-1].opts
    assert "height<=720" in opts["format"]  # small, but text stays readable
    assert opts["max_filesize"] > 0


def test_download_video_duration_unknown(tmp_path):
    f = PostFetcher(ydl_factory=factory(info={**INFO, "ext": "mp4"}))
    assert f.download_video("u", tmp_path)[1] is None


def test_download_video_missing_file(tmp_path):
    # e.g. yt-dlp skipped it for being over max_filesize
    f = PostFetcher(ydl_factory=factory(info={**INFO, "ext": "mp4"}, write_file=False))
    with pytest.raises(ExtractionError, match="Couldn't download the video"):
        f.download_video("u", tmp_path)


def test_download_video_errors_are_friendly(tmp_path):
    f = PostFetcher(ydl_factory=factory(error=DownloadError("Private video")))
    with pytest.raises(ExtractionError, match="login"):
        f.download_video("u", tmp_path)


def http(handler):
    return httpx2.Client(transport=httpx2.MockTransport(handler))


def test_save_thumbnail(tmp_path):
    def handler(request):
        return httpx2.Response(200, content=b"jpg!", headers={"content-type": "image/jpeg"})

    name = PostFetcher(http=http(handler)).save_thumbnail("https://cdn/x.jpg", tmp_path)
    assert name.endswith(".jpg")
    assert (tmp_path / name).read_bytes() == b"jpg!"


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(404, headers={"content-type": "image/jpeg"}),
        httpx2.Response(200, content=b"<html>", headers={"content-type": "text/html"}),
    ],
)
def test_save_thumbnail_rejects_bad_responses(tmp_path, response):
    assert PostFetcher(http=http(lambda r: response)).save_thumbnail("u", tmp_path) is None


def test_save_thumbnail_network_error(tmp_path):
    def handler(request):
        raise httpx2.ConnectError("down")

    assert PostFetcher(http=http(handler)).save_thumbnail("https://cdn/x", tmp_path) is None


def endless_image(sent):
    while True:
        sent.append(1)
        yield b"x" * 1024


def test_save_thumbnail_stops_reading_an_image_past_the_limit(tmp_path, monkeypatch):
    # Bug: the whole image was read into memory before its size was checked.
    monkeypatch.setattr(fetch, "MAX_THUMBNAIL_BYTES", 10 * 1024)
    sent: list[int] = []

    def chunks():
        return endless_image(sent)

    def handler(request):
        return httpx2.Response(200, content=chunks(), headers={"content-type": "image/jpeg"})

    assert PostFetcher(http=http(handler)).save_thumbnail("https://cdn/x", tmp_path) is None
    assert len(sent) <= 12
    assert list(tmp_path.iterdir()) == []


def test_save_thumbnail_refuses_a_declared_length_past_the_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "MAX_THUMBNAIL_BYTES", 10)
    sent: list[int] = []
    headers = {"content-type": "image/jpeg", "content-length": "11"}
    response = httpx2.Response(200, content=endless_image(sent), headers=headers)
    assert PostFetcher(http=http(lambda r: response)).save_thumbnail("u", tmp_path) is None
    assert sent == []


@pytest.mark.parametrize(
    "image_url",
    [
        ["https://cdn/x.jpg"],
        {"url": "https://cdn/x.jpg"},
        "",
        "/x.jpg",
        "ftp://cdn/x.jpg",
        "data:image/png;base64,AAAA",
        "javascript:alert(1)",
    ],
)
def test_save_thumbnail_ignores_addresses_that_are_not_web_links(tmp_path, image_url):
    def handler(request):
        raise AssertionError("nothing should be fetched")

    assert PostFetcher(http=http(handler)).save_thumbnail(image_url, tmp_path) is None


def test_save_thumbnail_treats_any_failure_as_no_photo(tmp_path):
    # Bug: only httpx's HTTPError was caught, but a malformed address raises InvalidURL,
    # which isn't one, and that failed the whole job.
    def handler(request):
        raise httpx2.InvalidURL("bad")

    assert PostFetcher(http=http(handler)).save_thumbnail("https://cdn/x", tmp_path) is None
    assert PostFetcher(http=http(handler)).save_thumbnail("https://[::1", tmp_path) is None


# TikTok photo posts (slideshows): yt-dlp has no extractor for /photo/ links, but the
# same post opens as /video/<id>, which gives the caption.


@pytest.mark.parametrize(
    "url, expected",
    [
        (
            "https://www.tiktok.com/@chef/photo/7355951654069423392?_r=1&_t=x",
            "https://www.tiktok.com/@chef/video/7355951654069423392",
        ),
        ("https://m.tiktok.com/@a.b_c/photo/12", "https://www.tiktok.com/@a.b_c/video/12"),
        ("https://www.tiktok.com/@chef/video/1", None),
        ("https://www.tiktok.com/@chef/photo/abc", None),
        ("https://www.instagram.com/@chef/photo/1", None),
        ("https://evil.example/www.tiktok.com/@chef/photo/1", None),
    ],
)
def test_tiktok_photo_as_video(url, expected):
    assert tiktok_photo_as_video(url) == expected


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://vm.tiktok.com/ZMabc/", True),
        ("https://vt.tiktok.com/ZSabc/", True),
        ("https://www.tiktok.com/t/ZPNQxERXR/", True),
        ("https://www.tiktok.com/@chef/video/1", False),
        ("https://www.tiktok.com/@chef/photo/1", False),
        ("https://example.com/t/abc", False),
    ],
)
def test_is_tiktok_short_link(url, expected):
    assert is_tiktok_short_link(url) == expected


PHOTO = "https://www.tiktok.com/@chef/photo/99?_r=1"
PHOTO_AS_VIDEO = "https://www.tiktok.com/@chef/video/99"


def redirecting(locations):
    """A client whose short links redirect along `locations` (url -> next url)."""
    seen = []

    def handler(request):
        seen.append((request.method, str(request.url)))
        target = locations.get(str(request.url))
        if target is None:
            return httpx2.Response(200)
        return httpx2.Response(301, headers={"location": target})

    return httpx2.Client(transport=httpx2.MockTransport(handler)), seen


def test_photo_post_link_needs_no_request():
    client, seen = redirecting({})
    assert PostFetcher(http=client).photo_post_as_video(PHOTO) == PHOTO_AS_VIDEO
    assert seen == []


def test_short_link_to_a_photo_post_is_resolved_without_following_it():
    short = "https://www.tiktok.com/t/ZPNQxERXR/"
    client, seen = redirecting({short: PHOTO})
    assert PostFetcher(http=client).photo_post_as_video(short) == PHOTO_AS_VIDEO
    assert seen == [("HEAD", short)]  # read the redirect; never load the post itself


def test_short_link_with_two_redirects():
    short, mid = "https://vm.tiktok.com/ZMabc/", "https://www.tiktok.com/t/ZPabc/"
    client, _ = redirecting({short: mid, mid: PHOTO})
    assert PostFetcher(http=client).photo_post_as_video(short) == PHOTO_AS_VIDEO


def test_short_link_to_a_video_is_left_alone():
    short = "https://vm.tiktok.com/ZMabc/"
    client, _ = redirecting({short: "https://www.tiktok.com/@chef/video/5"})
    assert PostFetcher(http=client).photo_post_as_video(short) is None


def test_short_link_that_cannot_be_resolved_is_left_to_yt_dlp():
    def broken(request):
        raise httpx2.ConnectError("no network")

    client = httpx2.Client(transport=httpx2.MockTransport(broken))
    assert PostFetcher(http=client).photo_post_as_video("https://vm.tiktok.com/x/") is None


def test_other_links_are_not_requested():
    client, seen = redirecting({})
    f = PostFetcher(http=client)
    assert f.photo_post_as_video("https://www.instagram.com/reel/x/") is None
    assert f.photo_post_as_video("https://www.tiktok.com/@chef/video/1") is None
    assert seen == []


def test_short_link_without_a_redirect_is_left_to_yt_dlp():
    client, seen = redirecting({})  # answers 200 with no location
    assert PostFetcher(http=client).photo_post_as_video("https://vm.tiktok.com/x/") is None
    assert seen == [("HEAD", "https://vm.tiktok.com/x/")]
