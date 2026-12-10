import httpx2
import pytest

from app.editor import safe_thumbnail
from app.extraction.fetch import PostMetadata
from app.extraction.pipeline import (
    CAPTION_ONLY_PHOTOS,
    CAPTION_ONLY_VIDEO,
    ON_SCREEN_WARNING,
    PHOTOS_WARNING,
    YOUR_PHOTOS_WARNING,
    Pipeline,
)
from app.extraction.schema import ExtractionError, RecipeDraft
from app.recipes import Ingredient

FOUND = RecipeDraft(
    found_recipe=True, name="Shrimp", ingredients=[Ingredient(item="shrimp", quantity=1, unit="lb")]
)
# A caption that names the ingredients but gives no amounts (job 49: "tender egg
# noodles, flaky tuna, peas" while the amounts were in the post's photos).
NAMES_ONLY = RecipeDraft(
    found_recipe=True, name="Tuna Casserole", ingredients=[Ingredient(item="tuna")]
)
NONE = RecipeDraft(found_recipe=False)


class FakeExtractor:
    def __init__(self, *results):
        self.results, self.inputs, self.images, self.notes = list(results), [], [], []

    def extract(self, text, images=(), note=""):
        self.inputs.append(text)
        self.images.append(list(images))
        self.notes.append(note)
        result = self.results.pop(0)
        if isinstance(result, Exception):  # Claude failed (e.g. timed out)
            raise result
        return RecipeDraft.from_dict(result.to_dict())  # fresh copy


class FakeFetcher:
    def __init__(self, caption="1 lb shrimp", thumbnail="https://cdn/t.jpg", error=None):
        self.meta = PostMetadata(
            url="u", platform="tiktok", description=caption, thumbnail_url=thumbnail
        )
        self.error = error
        self.photo_video_url = None  # what photo_post_as_video returns
        self.photo_count = 3  # photos download_photo_post_images finds
        self.photo_dirs = []
        self.urls = []
        self.audio_dirs = []
        self.video_dirs = []
        self.thumbnail_requests = []

    def photo_post_as_video(self, url):
        return self.photo_video_url

    def download_photo_post_images(self, url, dest_dir):
        self.photo_dirs.append(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        paths = [dest_dir / f"photo-{i:03d}.jpg" for i in range(1, self.photo_count + 1)]
        for path in paths:
            path.write_bytes(b"big")
        return paths

    def get_metadata(self, url):
        self.urls.append(url)
        if self.error:
            raise self.error
        return self.meta

    def download_audio(self, url, dest_dir):
        self.audio_dirs.append(dest_dir)
        path = dest_dir / "audio.m4a"
        path.write_bytes(b"a")
        return path

    def download_video(self, url, dest_dir):
        self.video_dirs.append(dest_dir)
        path = dest_dir / "video.mp4"
        path.write_bytes(b"v")
        return path, 30.0

    def save_thumbnail(self, image_url, dest_dir):
        self.thumbnail_requests.append(image_url)
        return "thumb.jpg"


class FakeFrames:
    def __init__(self, count=2, error=None):
        self.count, self.error, self.calls, self.shrunk = count, error, [], []

    def shrink_images(self, paths, out_dir):
        out_dir.mkdir(parents=True, exist_ok=True)
        out = []
        for path in paths:
            assert path.is_file()
            (out_dir / path.name).write_bytes(b"small")
            out.append(out_dir / path.name)
        self.shrunk.append(out)
        return out

    def extract_frames(self, video, out_dir, duration):
        self.calls.append((video, duration))
        assert video.is_file()
        if self.error:
            raise self.error
        out_dir.mkdir(parents=True, exist_ok=True)
        paths = [out_dir / f"frame-{i:03d}.jpg" for i in range(1, self.count + 1)]
        for path in paths:
            path.write_bytes(b"jpeg")
        return paths


class FakeTranscriber:
    def __init__(self, text="add two cups of rice", error=None):
        self.text, self.error, self.paths = text, error, []

    def transcribe(self, path):
        self.paths.append(path)
        assert path.is_file()
        if self.error:
            raise self.error
        return self.text


TIKTOK = "https://www.tiktok.com/@chef/video/1"


def make(tmp_path, extractor, fetcher=None, transcriber=None, http=None, frames=None):
    return Pipeline(
        fetcher=fetcher or FakeFetcher(),
        extractor=extractor,
        transcriber=transcriber,
        thumbnails_dir=tmp_path / "thumbs",
        work_dir=tmp_path / "work",
        http=http,
        frames=frames,
    )


def test_pasted_text(tmp_path):
    ex = FakeExtractor(FOUND)
    stages = []
    draft = make(tmp_path, ex).run("1 lb shrimp\n2 cloves garlic", stages.append)
    assert draft.name == "Shrimp"
    assert draft.source_url is None and draft.platform is None
    assert ex.inputs == ["1 lb shrimp\n2 cloves garlic"]
    assert stages == ["Reading your text…"]


def recipe_photos(tmp_path, count=2):
    """JPEG-looking files, as the job worker hands them over (design 6.2.3)."""
    folder = tmp_path / "uploads" / "job-1"
    folder.mkdir(parents=True)
    paths = []
    for n in range(1, count + 1):
        path = folder / f"{n}.jpg"
        path.write_bytes(b"\xff\xd8\xff photo %d" % n)
        paths.append(path)
    return paths


def test_photos_of_a_recipe_go_to_claude_in_order(tmp_path):
    ex = FakeExtractor(FOUND)
    stages = []
    photos = recipe_photos(tmp_path)
    draft = make(tmp_path, ex).run("", stages.append, photos)
    assert draft.name == "Shrimp"
    assert ex.images == [photos]
    assert "photos of a recipe" in ex.inputs[0] and ex.notes == [""]
    assert stages == ["Reading the photos…"]
    assert draft.warnings == [YOUR_PHOTOS_WARNING]
    assert draft.source_url is None and draft.platform is None


def test_photos_carry_the_typed_note_and_never_fetch_it(tmp_path):
    # A link typed next to photos is only a note: nothing is fetched.
    fetcher = FakeFetcher()
    ex = FakeExtractor(FOUND)
    make(tmp_path, ex, fetcher=fetcher).run(
        " https://www.tiktok.com/@a/video/1 ", photos=recipe_photos(tmp_path)
    )
    assert fetcher.urls == [] and fetcher.thumbnail_requests == []
    # The note goes to Claude as the user's own words, not inside the source (#161 review).
    assert ex.notes == ["https://www.tiktok.com/@a/video/1"]
    assert "tiktok" not in ex.inputs[0]


def test_first_photo_becomes_the_recipe_picture(tmp_path):
    photos = recipe_photos(tmp_path)
    draft = make(tmp_path, FakeExtractor(FOUND)).run("", photos=photos)
    assert safe_thumbnail(draft.thumbnail_path) == draft.thumbnail_path
    assert draft.thumbnail_path.endswith(".jpg")
    saved = tmp_path / "thumbs" / draft.thumbnail_path
    assert saved.read_bytes() == photos[0].read_bytes()


def test_photo_picture_failure_is_only_a_missing_picture(tmp_path):
    pipeline = make(tmp_path, FakeExtractor(FOUND))
    pipeline.thumbnails_dir.parent.mkdir(parents=True, exist_ok=True)
    pipeline.thumbnails_dir.write_text("a file where the folder should be")
    draft = pipeline.run("", photos=recipe_photos(tmp_path))
    assert draft.name == "Shrimp" and draft.thumbnail_path is None


def test_photos_without_a_recipe(tmp_path):
    with pytest.raises(ExtractionError, match="Couldn't find a recipe in these photos"):
        make(tmp_path, FakeExtractor(NONE)).run("", photos=recipe_photos(tmp_path))


def test_pasted_text_without_recipe(tmp_path):
    with pytest.raises(ExtractionError, match="No recipe found in that text"):
        make(tmp_path, FakeExtractor(RecipeDraft(found_recipe=False))).run("hello")


def test_share_text_fetches_the_link_inside(tmp_path):
    # design 6.2.2: one social link in one short line of share text
    fetcher, ex = FakeFetcher(), FakeExtractor(FOUND)
    share = "Check out @chef's video! #birria https://vm.tiktok.com/ZMabc/ "
    draft = make(tmp_path, ex, fetcher).run(share)
    assert fetcher.urls == ["https://vm.tiktok.com/ZMabc/"]
    assert (draft.source_url, draft.platform) == ("https://vm.tiktok.com/ZMabc/", "tiktok")
    assert ex.inputs == ["1 lb shrimp"]  # the caption, not the share text


def test_recipe_text_citing_a_link_is_still_text(tmp_path):
    fetcher, ex = FakeFetcher(), FakeExtractor(FOUND)
    text = "1 lb shrimp\n2 cloves garlic\nFrom https://www.tiktok.com/@chef/video/1"
    make(tmp_path, ex, fetcher).run(text)
    assert fetcher.urls == []
    assert ex.inputs == [text]


def test_empty_input(tmp_path):
    with pytest.raises(ExtractionError, match="Paste a link"):
        make(tmp_path, FakeExtractor()).run("   ")


def test_recipe_in_caption_skips_audio(tmp_path):
    fetcher, tr = FakeFetcher(), FakeTranscriber()
    stages = []
    draft = make(tmp_path, FakeExtractor(FOUND), fetcher, tr).run(TIKTOK, stages.append)
    assert draft.found_recipe
    assert (draft.source_url, draft.platform, draft.thumbnail_path) == (
        TIKTOK,
        "tiktok",
        "thumb.jpg",
    )
    assert fetcher.audio_dirs == [] and tr.paths == []
    assert stages == ["Fetching the post…", "Reading the caption…"]


def test_spoken_recipe_uses_transcript_and_cleans_up(tmp_path):
    ex = FakeExtractor(RecipeDraft(found_recipe=False), FOUND)
    fetcher, tr = FakeFetcher(caption="so good!! #dinner"), FakeTranscriber()
    stages = []
    draft = make(tmp_path, ex, fetcher, tr).run(TIKTOK, stages.append)
    assert draft.found_recipe and draft.thumbnail_path == "thumb.jpg"
    assert ex.inputs[1] == (
        "Caption:\nso good!! #dinner\n\nSpoken in the video:\nadd two cups of rice"
    )
    assert stages == [
        "Fetching the post…",
        "Reading the caption…",
        "Listening to the video…",
        "Reading the transcript…",
    ]
    assert not fetcher.audio_dirs[0].exists()  # temp audio deleted


def test_empty_caption_goes_straight_to_audio(tmp_path):
    ex = FakeExtractor(FOUND)
    make(tmp_path, ex, FakeFetcher(caption=""), FakeTranscriber()).run(TIKTOK)
    assert len(ex.inputs) == 1 and "Spoken in the video" in ex.inputs[0]


def test_no_recipe_anywhere(tmp_path):
    ex = FakeExtractor(RecipeDraft(found_recipe=False), RecipeDraft(found_recipe=False))
    with pytest.raises(ExtractionError, match="Couldn't find a recipe"):
        make(tmp_path, ex, FakeFetcher(), FakeTranscriber()).run(TIKTOK)


def test_nothing_set_up_to_read_the_video(tmp_path):
    with pytest.raises(ExtractionError, match="ffmpeg.*TRANSCRIBE_API_KEY"):
        make(tmp_path, FakeExtractor(RecipeDraft(found_recipe=False))).run(TIKTOK)


def test_on_screen_text_is_read_when_the_caption_has_no_recipe(tmp_path):
    ex = FakeExtractor(RecipeDraft(found_recipe=False), FOUND)
    fetcher, fr = FakeFetcher(caption="so good!! #dinner"), FakeFrames(count=2)
    stages = []
    draft = make(tmp_path, ex, fetcher, frames=fr).run(TIKTOK, stages.append)
    assert draft.found_recipe and draft.thumbnail_path == "thumb.jpg"
    assert ex.inputs[1] == (
        "Caption:\nso good!! #dinner\n\nThe images are frames from the video, in order."
    )
    assert [p.name for p in ex.images[1]] == ["frame-001.jpg", "frame-002.jpg"]
    assert fr.calls[0][1] == 30.0  # the video's length sets the frame spacing
    assert any("on-screen text" in w for w in draft.warnings)
    assert stages == [
        "Fetching the post…",
        "Reading the caption…",
        "Watching the video…",
        "Reading the on-screen text…",
    ]
    assert not fetcher.video_dirs[0].exists()  # video and frames deleted


def test_empty_caption_goes_straight_to_frames(tmp_path):
    ex = FakeExtractor(FOUND)
    make(tmp_path, ex, FakeFetcher(caption=""), frames=FakeFrames()).run(TIKTOK)
    assert len(ex.inputs) == 1 and ex.inputs[0].startswith("Caption:\n(none)")


def test_transcript_comes_before_the_frames(tmp_path):
    # Speech-to-text is far cheaper than ~20 images, so frames are only the backup.
    ex = FakeExtractor(RecipeDraft(found_recipe=False), FOUND)
    fetcher, tr, fr = FakeFetcher(), FakeTranscriber(), FakeFrames()
    draft = make(tmp_path, ex, fetcher, tr, frames=fr).run(TIKTOK)
    assert draft.found_recipe and len(tr.paths) == 1
    assert fr.calls == [] and fetcher.video_dirs == []
    assert not any("on-screen text" in w for w in draft.warnings)


def test_frames_are_tried_when_the_transcript_has_no_recipe(tmp_path):
    no = RecipeDraft(found_recipe=False)
    ex = FakeExtractor(no, no, FOUND)
    tr, fr = FakeTranscriber(), FakeFrames()
    stages = []
    draft = make(tmp_path, ex, FakeFetcher(), tr, frames=fr).run(TIKTOK, stages.append)
    assert draft.found_recipe and len(tr.paths) == 1 and len(fr.calls) == 1
    assert "Spoken in the video" in ex.inputs[1] and ex.images[1] == []
    assert len(ex.images[2]) == 2
    assert any("on-screen text" in w for w in draft.warnings)
    assert stages[-4:] == [
        "Listening to the video…",
        "Reading the transcript…",
        "Watching the video…",
        "Reading the on-screen text…",
    ]


def test_frames_are_tried_when_transcription_fails(tmp_path, caplog):
    # e.g. a video too long to transcribe, or OpenAI down: the frames still work.
    ex = FakeExtractor(RecipeDraft(found_recipe=False), FOUND)
    tr = FakeTranscriber(error=ExtractionError("This video is too long to transcribe."))
    fetcher = FakeFetcher()
    draft = make(tmp_path, ex, fetcher, tr, frames=FakeFrames()).run(TIKTOK)
    assert draft.found_recipe and len(ex.images[1]) == 2
    assert not fetcher.audio_dirs[0].exists()  # audio still cleaned up
    assert any("too long to transcribe" in r.getMessage() for r in caplog.records)


def test_failed_transcription_is_named_when_the_frames_find_nothing(tmp_path):
    # Bug (code review): the transcription error was only logged, so a revoked
    # OpenAI key showed up as "Couldn't find a recipe in this post".
    no = RecipeDraft(found_recipe=False)
    tr = FakeTranscriber(error=ExtractionError("The transcription API key is missing or invalid."))
    with pytest.raises(ExtractionError) as info:
        make(tmp_path, FakeExtractor(no, no), FakeFetcher(), tr, frames=FakeFrames()).run(TIKTOK)
    message = str(info.value)
    assert "transcription API key is missing or invalid" in message
    assert "on-screen text" in message
    # Bug (second review): "had no recipe either", though the speech was never read.
    assert "either" not in message


def test_failed_transcription_is_named_when_the_frames_fail_too(tmp_path):
    tr = FakeTranscriber(error=ExtractionError("Transcription failed (500)."))
    fr = FakeFrames(error=ExtractionError("Couldn't read the video."))
    ex = FakeExtractor(RecipeDraft(found_recipe=False))
    with pytest.raises(ExtractionError) as info:
        make(tmp_path, ex, FakeFetcher(), tr, frames=fr).run(TIKTOK)
    assert "Transcription failed (500)." in str(info.value)
    assert "Couldn't read the video." in str(info.value)


def test_no_recipe_in_caption_or_frames(tmp_path):
    no = RecipeDraft(found_recipe=False)
    with pytest.raises(ExtractionError, match="Couldn't find a recipe"):
        make(tmp_path, FakeExtractor(no, no), frames=FakeFrames()).run(TIKTOK)


def test_frame_error_still_cleans_up(tmp_path):
    fetcher = FakeFetcher(caption="")
    fr = FakeFrames(error=ExtractionError("Couldn't read the video."))
    with pytest.raises(ExtractionError, match="Couldn't read the video"):
        make(tmp_path, FakeExtractor(), fetcher, frames=fr).run(TIKTOK)
    assert not fetcher.video_dirs[0].exists()


def test_transcription_error_still_cleans_up(tmp_path):
    fetcher = FakeFetcher(caption="")
    tr = FakeTranscriber(error=ExtractionError("Transcription failed (500)."))
    with pytest.raises(ExtractionError, match="500"):
        make(tmp_path, FakeExtractor(), fetcher, tr).run(TIKTOK)
    assert not fetcher.audio_dirs[0].exists()


def test_fetch_error_propagates(tmp_path):
    fetcher = FakeFetcher(error=ExtractionError("This post needs a login"))
    with pytest.raises(ExtractionError, match="login"):
        make(tmp_path, FakeExtractor(), fetcher).run("https://www.instagram.com/reel/x/")


def test_missing_thumbnail_is_fine(tmp_path):
    fetcher = FakeFetcher(thumbnail=None)
    draft = make(tmp_path, FakeExtractor(FOUND), fetcher).run(TIKTOK)
    assert draft.thumbnail_path is None and fetcher.thumbnail_requests == []


BLOG_HTML = (
    '<html><head><meta property="og:image" content="https://blog/og.jpg"></head>'
    "<body><h1>Soup</h1><p>2 cups stock</p></body></html>"
)


def blog_http(html=BLOG_HTML):
    return httpx2.Client(
        transport=httpx2.MockTransport(
            lambda r: httpx2.Response(200, text=html, headers={"content-type": "text/html"})
        )
    )


def test_blog_page(tmp_path):
    ex, fetcher = FakeExtractor(FOUND), FakeFetcher()
    stages = []
    draft = make(tmp_path, ex, fetcher, http=blog_http()).run(
        "https://blog.example/soup", stages.append
    )
    assert ex.inputs == ["Soup\n2 cups stock"]
    assert draft.platform == "web" and draft.thumbnail_path == "thumb.jpg"
    assert fetcher.thumbnail_requests == ["https://blog/og.jpg"]
    assert stages == ["Reading the page…", "Finding the recipe…"]


def test_blog_page_without_recipe(tmp_path):
    ex = FakeExtractor(RecipeDraft(found_recipe=False))
    with pytest.raises(ExtractionError, match="No recipe found on that page"):
        make(tmp_path, ex, http=blog_http()).run("https://blog.example/about")


def test_truncated_page_adds_warning(tmp_path, monkeypatch):
    from app.extraction import web

    monkeypatch.setattr(web, "MAX_TEXT_CHARS", 5)
    draft = make(tmp_path, FakeExtractor(FOUND), http=blog_http()).run("https://blog.example/x")
    assert any("very long" in w for w in draft.warnings)


def test_build_pipeline_from_settings(tmp_path, monkeypatch):
    from app.config import get_settings
    from app.extraction import frames
    from app.extraction.pipeline import build_pipeline

    base = {"DATA_DIR": str(tmp_path), "ANTHROPIC_API_KEY": "sk-ant-test"}
    monkeypatch.setattr(frames, "find_ffmpeg", lambda: None)
    p = build_pipeline(get_settings(base))
    assert p.transcriber is None and p.frames is None
    assert p.extractor.model == "claude-opus-5-5"
    assert p.extractor.effort == "low"
    assert p.thumbnails_dir == tmp_path / "thumbnails"
    p = build_pipeline(
        get_settings(
            {
                **base,
                "TRANSCRIBE_API_KEY": "sk-x",
                "CLAUDE_MODEL": "claude-haiku-5-5",
                "CLAUDE_EFFORT": "max",
            }
        )
    )
    assert p.transcriber is not None
    assert p.extractor.model == "claude-haiku-5-5"
    assert p.extractor.effort == "max"
    monkeypatch.setattr(frames, "find_ffmpeg", lambda: "/usr/bin/ffmpeg")
    assert build_pipeline(get_settings(base)).frames.ffmpeg == "/usr/bin/ffmpeg"


class BrokenThumbnailFetcher(FakeFetcher):
    def save_thumbnail(self, image_url, dest_dir):
        raise TypeError("a bad image address")


def test_a_thumbnail_that_fails_never_fails_the_recipe(tmp_path):
    # Bug: an error saving the photo, raised after Claude had already read the recipe
    # (and been paid for), failed the whole job.
    draft = make(tmp_path, FakeExtractor(FOUND), BrokenThumbnailFetcher()).run(TIKTOK)
    assert draft.name == "Shrimp" and draft.thumbnail_path is None
    draft = make(tmp_path, FakeExtractor(FOUND), BrokenThumbnailFetcher(), http=blog_http()).run(
        "https://blog.example/soup"
    )
    assert draft.name == "Shrimp" and draft.thumbnail_path is None


def test_a_relative_page_image_is_resolved_against_the_page(tmp_path):
    fetcher = FakeFetcher()
    html = BLOG_HTML.replace("https://blog/og.jpg", "/img/og.jpg")
    make(tmp_path, FakeExtractor(FOUND), fetcher, http=blog_http(html)).run(
        "https://blog.example/recipes/soup"
    )
    assert fetcher.thumbnail_requests == ["https://blog.example/img/og.jpg"]


PHOTO_SHORT = "https://www.tiktok.com/t/ZPNQxERXR/"
PHOTO_AS_VIDEO = "https://www.tiktok.com/@chef/video/99"


def test_photo_post_is_fetched_as_its_video_link(tmp_path):
    fetcher = FakeFetcher()
    fetcher.photo_video_url = PHOTO_AS_VIDEO
    draft = make(tmp_path, FakeExtractor(FOUND), fetcher).run(PHOTO_SHORT)
    assert fetcher.urls == [PHOTO_AS_VIDEO]
    assert draft.source_url == PHOTO_SHORT  # the link the user shared is kept


def test_photo_post_recipe_is_read_from_its_photos(tmp_path):
    fetcher, tr, fr = FakeFetcher(caption="my fav pot pie"), FakeTranscriber(), FakeFrames()
    fetcher.photo_video_url = PHOTO_AS_VIDEO
    ex = FakeExtractor(RecipeDraft(found_recipe=False), FOUND)
    stages = []
    draft = make(tmp_path, ex, fetcher, tr, frames=fr).run(PHOTO_SHORT, stages.append)
    assert draft.found_recipe and draft.source_url == PHOTO_SHORT
    assert ex.inputs[1] == (
        "Caption:\nmy fav pot pie\n\nThe images are the post's photos, in order."
    )
    assert [p.name for p in ex.images[1]] == ["photo-001.jpg", "photo-002.jpg", "photo-003.jpg"]
    assert all(p.parent.name == "small" for p in ex.images[1])  # the shrunk copies
    assert any("photos" in w and "Check the amounts" in w for w in draft.warnings)
    assert stages[-2:] == ["Looking at the photos…", "Reading the photos…"]
    # Its only audio is background music and it has no video to take frames from.
    assert tr.paths == [] and fr.calls == []
    assert not fetcher.photo_dirs[0].exists()  # photos deleted afterwards


def test_photo_post_with_no_recipe_in_caption_or_photos(tmp_path):
    fetcher = FakeFetcher(caption="so good")
    fetcher.photo_video_url = PHOTO_AS_VIDEO
    no = RecipeDraft(found_recipe=False)
    with pytest.raises(ExtractionError, match="caption or photos"):
        make(tmp_path, FakeExtractor(no, no), fetcher, frames=FakeFrames()).run(PHOTO_SHORT)
    assert not fetcher.photo_dirs[0].exists()


def test_photo_post_whose_photos_cannot_be_fetched(tmp_path):
    fetcher, fr = FakeFetcher(caption="so good"), FakeFrames()
    fetcher.photo_video_url = PHOTO_AS_VIDEO
    fetcher.photo_count = 0
    ex = FakeExtractor(RecipeDraft(found_recipe=False))
    with pytest.raises(ExtractionError, match="Couldn't get this photo post's photos"):
        make(tmp_path, ex, fetcher, frames=fr).run(PHOTO_SHORT)
    assert len(ex.inputs) == 1 and fr.shrunk == []  # Claude isn't asked again


def test_photo_post_without_ffmpeg_says_the_recipe_is_in_the_photos(tmp_path):
    # Full-size photos are ~2 MB each: too big to send without shrinking them first.
    fetcher = FakeFetcher(caption="so good")
    fetcher.photo_video_url = PHOTO_AS_VIDEO
    ex = FakeExtractor(RecipeDraft(found_recipe=False))
    with pytest.raises(ExtractionError, match="photo post.*photos"):
        make(tmp_path, ex, fetcher, FakeTranscriber()).run(PHOTO_SHORT)
    assert fetcher.photo_dirs == []


# A caption that names the ingredients but gives no amounts doesn't end the job:
# the amounts are often in the photos, the speech or on screen (job 49).


def _photo_fetcher():
    fetcher = FakeFetcher(caption="tender egg noodles, flaky tuna, peas")
    fetcher.photo_video_url = PHOTO_AS_VIDEO
    return fetcher


def test_photo_post_caption_without_amounts_reads_the_photos(tmp_path):
    fetcher, fr = _photo_fetcher(), FakeFrames()
    ex = FakeExtractor(NAMES_ONLY, FOUND)
    draft = make(tmp_path, ex, fetcher, frames=fr).run(PHOTO_SHORT)
    assert draft.name == "Shrimp" and draft.ingredients[0].quantity == 1
    assert len(ex.images[1]) == 3 and "tender egg noodles" in ex.inputs[1]
    assert any("photos" in w and "Check the amounts" in w for w in draft.warnings)
    assert draft.thumbnail_path == "thumb.jpg"


def test_photo_post_keeps_the_caption_when_the_photos_have_no_recipe(tmp_path):
    fetcher = _photo_fetcher()
    draft = make(tmp_path, FakeExtractor(NAMES_ONLY, NONE), fetcher, frames=FakeFrames()).run(
        PHOTO_SHORT
    )
    assert draft.name == "Tuna Casserole" and draft.thumbnail_path == "thumb.jpg"
    assert PHOTOS_WARNING not in draft.warnings  # not read from the photos
    assert draft.warnings[-1] == CAPTION_ONLY_PHOTOS  # but says it tried


def test_photo_post_keeps_the_caption_when_the_photos_cannot_be_fetched(tmp_path):
    fetcher = _photo_fetcher()
    fetcher.photo_count = 0
    ex = FakeExtractor(NAMES_ONLY)
    draft = make(tmp_path, ex, fetcher, frames=FakeFrames()).run(PHOTO_SHORT)
    assert draft.name == "Tuna Casserole" and len(ex.inputs) == 1


def test_photo_post_keeps_the_caption_without_ffmpeg(tmp_path):
    fetcher = _photo_fetcher()
    draft = make(tmp_path, FakeExtractor(NAMES_ONLY), fetcher).run(PHOTO_SHORT)
    assert draft.name == "Tuna Casserole" and fetcher.photo_dirs == []


def test_video_caption_without_amounts_tries_the_transcript(tmp_path):
    # Spoken recipes rarely give amounts either, so a transcript recipe ends it
    # (even without amounts); frames are only for when speech has no recipe.
    tr, fr = FakeTranscriber(), FakeFrames()
    ex = FakeExtractor(NAMES_ONLY, NAMES_ONLY)
    draft = make(tmp_path, ex, FakeFetcher(), tr, frames=fr).run(TIKTOK)
    assert draft.found_recipe and len(tr.paths) == 1 and "Spoken in the video" in ex.inputs[1]
    assert fr.calls == []


def test_video_caption_without_amounts_goes_on_to_the_frames(tmp_path):
    ex = FakeExtractor(NAMES_ONLY, NONE, FOUND)
    fr = FakeFrames()
    draft = make(tmp_path, ex, FakeFetcher(), FakeTranscriber(), frames=fr).run(TIKTOK)
    assert draft.name == "Shrimp" and len(fr.calls) == 1
    assert any("on-screen text" in w for w in draft.warnings)


def test_video_keeps_the_caption_when_nothing_else_has_a_recipe(tmp_path):
    ex = FakeExtractor(NAMES_ONLY, NONE, NONE)
    draft = make(tmp_path, ex, FakeFetcher(), FakeTranscriber(), frames=FakeFrames()).run(TIKTOK)
    assert draft.name == "Tuna Casserole" and draft.thumbnail_path == "thumb.jpg"
    assert ON_SCREEN_WARNING not in draft.warnings
    assert draft.warnings[-1] == CAPTION_ONLY_VIDEO


def test_video_keeps_the_caption_when_the_later_steps_fail(tmp_path):
    tr = FakeTranscriber(error=ExtractionError("Transcription failed (500)."))
    fr = FakeFrames(error=ExtractionError("Couldn't read the video."))
    draft = make(tmp_path, FakeExtractor(NAMES_ONLY), FakeFetcher(), tr, frames=fr).run(TIKTOK)
    assert draft.name == "Tuna Casserole"


def test_video_keeps_the_caption_when_transcription_fails_without_ffmpeg(tmp_path):
    tr = FakeTranscriber(error=ExtractionError("Transcription failed (500)."))
    draft = make(tmp_path, FakeExtractor(NAMES_ONLY), FakeFetcher(), tr).run(TIKTOK)
    assert draft.name == "Tuna Casserole"


def test_video_keeps_the_caption_when_nothing_is_set_up_to_read_it(tmp_path):
    draft = make(tmp_path, FakeExtractor(NAMES_ONLY), FakeFetcher()).run(TIKTOK)
    assert draft.name == "Tuna Casserole"


# From the second code review (2026-12-01): a failed Claude call mustn't throw
# away a recipe already read, or skip the steps that could still find one, and
# falling back to the caption says so.

TIMED_OUT = ExtractionError("Claude took too long to answer. Try again.")


def test_every_fallback_to_the_caption_says_so(tmp_path):
    fetcher = _photo_fetcher()
    fetcher.photo_count = 0  # the photos can't be fetched
    draft = make(tmp_path, FakeExtractor(NAMES_ONLY), fetcher, frames=FakeFrames()).run(PHOTO_SHORT)
    assert draft.warnings[-1] == CAPTION_ONLY_PHOTOS
    draft = make(tmp_path, FakeExtractor(NAMES_ONLY), _photo_fetcher()).run(PHOTO_SHORT)
    assert draft.warnings[-1] == CAPTION_ONLY_PHOTOS  # no ffmpeg
    draft = make(tmp_path, FakeExtractor(NAMES_ONLY), FakeFetcher()).run(TIKTOK)
    assert draft.warnings[-1] == CAPTION_ONLY_VIDEO  # nothing set up
    fr = FakeFrames(error=ExtractionError("Couldn't read the video."))
    draft = make(tmp_path, FakeExtractor(NAMES_ONLY), FakeFetcher(), frames=fr).run(TIKTOK)
    assert draft.warnings[-1] == CAPTION_ONLY_VIDEO


def test_a_failed_transcript_read_keeps_the_caption(tmp_path):
    # Bug: Claude timing out on the transcript failed the whole job, though the
    # caption's recipe had already been read.
    ex = FakeExtractor(NAMES_ONLY, TIMED_OUT)
    draft = make(tmp_path, ex, FakeFetcher(), FakeTranscriber()).run(TIKTOK)
    assert draft.name == "Tuna Casserole" and draft.warnings[-1] == CAPTION_ONLY_VIDEO


def test_a_failed_transcript_read_goes_on_to_the_frames(tmp_path):
    ex = FakeExtractor(NAMES_ONLY, TIMED_OUT, FOUND)
    fr = FakeFrames()
    draft = make(tmp_path, ex, FakeFetcher(), FakeTranscriber(), frames=fr).run(TIKTOK)
    assert draft.name == "Shrimp" and len(fr.calls) == 1


def test_a_failed_transcript_read_with_nothing_else_is_reported(tmp_path):
    ex = FakeExtractor(NONE, TIMED_OUT)
    with pytest.raises(ExtractionError, match="took too long"):
        make(tmp_path, ex, FakeFetcher(), FakeTranscriber()).run(TIKTOK)


def test_a_failed_caption_read_goes_on_to_the_speech(tmp_path):
    # Bug: Claude timing out on the caption failed the job without trying the
    # speech or the frames.
    ex = FakeExtractor(TIMED_OUT, FOUND)
    tr = FakeTranscriber()
    draft = make(tmp_path, ex, FakeFetcher(), tr).run(TIKTOK)
    assert draft.name == "Shrimp" and len(tr.paths) == 1


def test_a_failed_caption_read_goes_on_to_the_photos(tmp_path):
    ex = FakeExtractor(TIMED_OUT, FOUND)
    draft = make(tmp_path, ex, _photo_fetcher(), frames=FakeFrames()).run(PHOTO_SHORT)
    assert draft.name == "Shrimp" and PHOTOS_WARNING in draft.warnings


def test_a_failed_caption_read_with_nothing_else_to_try_is_reported(tmp_path):
    with pytest.raises(ExtractionError, match="^Claude took too long to answer. Try again.$"):
        make(tmp_path, FakeExtractor(TIMED_OUT), FakeFetcher()).run(TIKTOK)
    with pytest.raises(ExtractionError, match="^Claude took too long to answer. Try again.$"):
        make(tmp_path, FakeExtractor(TIMED_OUT), _photo_fetcher()).run(PHOTO_SHORT)


def test_a_failed_caption_read_is_named_when_the_rest_fails_too(tmp_path):
    ex = FakeExtractor(TIMED_OUT, NONE)
    with pytest.raises(ExtractionError) as info:
        make(tmp_path, ex, FakeFetcher(), FakeTranscriber()).run(TIKTOK)
    assert str(info.value).startswith("Claude took too long")
    assert "Couldn't find a recipe" in str(info.value)


def test_the_same_failure_twice_is_said_once(tmp_path):
    # e.g. a bad Claude key fails the caption and the photos alike.
    ex = FakeExtractor(TIMED_OUT, TIMED_OUT)
    with pytest.raises(ExtractionError, match="^Claude took too long to answer. Try again.$"):
        make(tmp_path, ex, _photo_fetcher(), frames=FakeFrames()).run(PHOTO_SHORT)
