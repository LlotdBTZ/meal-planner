"""Link (or pasted text) -> RecipeDraft (design §6.2).

Order for social posts, cheapest first: the caption. Only if that has no
recipe, download the audio, transcribe it (needs a transcription key), and read
caption + transcript together. Only if that has none either (or isn't set up,
or fails), read the on-screen text from still frames of the video (needs ffmpeg).
"""

from __future__ import annotations

import logging
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urljoin

import httpx2

from app.config import Settings
from app.extraction import frames as frames_mod
from app.extraction.fetch import SOCIAL_PLATFORMS, PostFetcher, detect_platform, is_url
from app.extraction.frames import FfmpegFrames, FrameExtractor
from app.extraction.llm import ClaudeExtractor, RecipeExtractor
from app.extraction.platforms import shared_link
from app.extraction.schema import ExtractionError, RecipeDraft
from app.extraction.transcribe import OpenAITranscriber, Transcriber
from app.extraction.web import fetch_page

log = logging.getLogger(__name__)

StageCallback = Callable[[str], None]

NO_RECIPE = "Couldn't find a recipe in this post. Paste the ingredients instead."
NOTHING_TO_READ_VIDEO = (
    "No recipe in the caption, and reading the video isn't set up (ffmpeg on the Pi, "
    "or TRANSCRIBE_API_KEY). Paste the ingredients instead."
)
PHOTO_POST_NO_RECIPE = (
    "This is a TikTok photo post, and its caption has no recipe. Reading its photos "
    "needs ffmpeg on the Pi. Paste the ingredients instead."
)
PHOTOS_UNAVAILABLE = (
    "Couldn't get this photo post's photos from TikTok. Paste the ingredients instead."
)
PHOTO_POST_NOTHING = (
    "Couldn't find a recipe in this photo post's caption or photos. Paste the ingredients instead."
)
ON_SCREEN_WARNING = "Read from on-screen text in the video. Check the amounts."
PHOTOS_WARNING = "Read from the post's photos. Check the amounts."


class Pipeline:
    def __init__(
        self,
        fetcher: PostFetcher,
        extractor: RecipeExtractor,
        transcriber: Transcriber | None,
        thumbnails_dir: Path,
        work_dir: Path,
        http: httpx2.Client | None = None,
        frames: FrameExtractor | None = None,
    ) -> None:
        self.fetcher = fetcher
        self.extractor = extractor
        self.transcriber = transcriber
        self.frames = frames
        self.thumbnails_dir = thumbnails_dir
        self.work_dir = work_dir
        self.http = http or httpx2.Client(timeout=20.0, follow_redirects=True)

    def run(self, url_or_text: str, on_stage: StageCallback = lambda _: None) -> RecipeDraft:
        source = url_or_text.strip()
        if not source:
            raise ExtractionError("Paste a link or some recipe text first.")
        # Share text around one social link is fetched as that link (design 6.2.2).
        source = shared_link(source) or source
        if not is_url(source):
            on_stage("Reading your text…")
            return self._require_recipe(
                self.extractor.extract(source), "No recipe found in that text."
            )

        platform = detect_platform(source)
        if platform in SOCIAL_PLATFORMS:
            draft = self._from_social(source, on_stage)
        else:
            draft = self._from_web(source, on_stage)
        draft.source_url = source
        draft.platform = platform
        return draft

    @staticmethod
    def _require_recipe(draft: RecipeDraft, message: str = NO_RECIPE) -> RecipeDraft:
        if not draft.found_recipe:
            raise ExtractionError(message)
        return draft

    def _thumbnail(self, image_url: str | None) -> str | None:
        """Save the recipe's photo. A failure here is only a missing photo: the recipe
        has already been read (and Claude paid for), so it must never fail the job."""
        if not image_url:
            return None
        try:
            return self.fetcher.save_thumbnail(image_url, self.thumbnails_dir)
        except Exception:
            log.warning("Couldn't save the thumbnail %s", image_url, exc_info=True)
            return None

    def _from_social(self, url: str, on_stage: StageCallback) -> RecipeDraft:
        on_stage("Fetching the post…")
        # A TikTok photo post is read through its /video/ link (yt-dlp can't open
        # /photo/ links). The link the user shared is still what gets saved.
        photo_as_video = self.fetcher.photo_post_as_video(url)
        meta = self.fetcher.get_metadata(photo_as_video or url)
        caption = meta.caption

        draft = RecipeDraft(found_recipe=False)
        if caption:
            on_stage("Reading the caption…")
            draft = self.extractor.extract(caption)

        if not draft.found_recipe and photo_as_video:
            # Its only audio is background music and there's no video to take frames
            # from, so speech-to-text and frames would cost money and find nothing.
            # The recipe is usually in the photos. Full-size ones are ~2 MB each, so
            # they're only sent once ffmpeg has shrunk them.
            if self.frames is None:
                raise ExtractionError(PHOTO_POST_NO_RECIPE)
            draft = self._read_photos(photo_as_video, caption, self.frames, on_stage)
            if not draft.found_recipe:
                raise ExtractionError(PHOTO_POST_NOTHING)
            draft.warnings.append(PHOTOS_WARNING)
            draft.thumbnail_path = self._thumbnail(meta.thumbnail_url)
            return draft

        if not draft.found_recipe and self.frames is None and self.transcriber is None:
            raise ExtractionError(NOTHING_TO_READ_VIDEO)

        # Speech first: it costs far less than ~20 images. Frames are the backup.
        transcription_error: ExtractionError | None = None
        if not draft.found_recipe and self.transcriber is not None:
            try:
                transcript = self._transcribe(url, on_stage)
            except ExtractionError as e:
                if self.frames is None:
                    raise
                log.warning("Transcription failed, trying on-screen text: %s", e)
                transcription_error = e
            else:
                on_stage("Reading the transcript…")
                text = f"Caption:\n{caption}\n\nSpoken in the video:\n{transcript}"
                draft = self.extractor.extract(text)

        if not draft.found_recipe and self.frames is not None:
            try:
                draft = self._read_screen(url, caption, self.frames, on_stage)
            except ExtractionError as e:
                # Name both failures: a broken TRANSCRIBE_API_KEY mustn't hide behind
                # a frames error.
                if transcription_error is None:
                    raise
                raise ExtractionError(f"{transcription_error} Then: {e}") from e
            if draft.found_recipe:
                draft.warnings.append(ON_SCREEN_WARNING)
            elif transcription_error is not None:
                raise ExtractionError(
                    f"{transcription_error} The on-screen text had no recipe either. "
                    "Paste the ingredients instead."
                )

        self._require_recipe(draft)
        draft.thumbnail_path = self._thumbnail(meta.thumbnail_url)
        return draft

    def _read_photos(
        self, url: str, caption: str, frames: FrameExtractor, on_stage: StageCallback
    ) -> RecipeDraft:
        on_stage("Looking at the photos…")
        self.work_dir.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix="photos-", dir=self.work_dir))
        try:
            photos = self.fetcher.download_photo_post_images(url, tmp / "full")
            if not photos:
                raise ExtractionError(PHOTOS_UNAVAILABLE)
            images = frames.shrink_images(photos, tmp / "small")
            on_stage("Reading the photos…")
            text = f"Caption:\n{caption or '(none)'}\n\nThe images are the post's photos, in order."
            return self.extractor.extract(text, images=images)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _read_screen(
        self, url: str, caption: str, frames: FrameExtractor, on_stage: StageCallback
    ) -> RecipeDraft:
        on_stage("Watching the video…")
        self.work_dir.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix="video-", dir=self.work_dir))
        try:
            video, duration = self.fetcher.download_video(url, tmp)
            images = frames.extract_frames(video, tmp / "frames", duration)
            on_stage("Reading the on-screen text…")
            text = (
                f"Caption:\n{caption or '(none)'}\n\n"
                "The images are frames from the video, in order."
            )
            return self.extractor.extract(text, images=images)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _transcribe(self, url: str, on_stage: StageCallback) -> str:
        on_stage("Listening to the video…")
        self.work_dir.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix="audio-", dir=self.work_dir))
        try:
            audio = self.fetcher.download_audio(url, tmp)
            if self.transcriber is None:  # callers check first; asserts vanish under -O
                raise RuntimeError("_transcribe called without a transcriber")
            return self.transcriber.transcribe(audio)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _from_web(self, url: str, on_stage: StageCallback) -> RecipeDraft:
        on_stage("Reading the page…")
        page = fetch_page(url, self.http)
        on_stage("Finding the recipe…")
        draft = self._require_recipe(
            self.extractor.extract(page.text), "No recipe found on that page."
        )
        if page.truncated:
            draft.warnings.append("The page was very long; only the first part was read.")
        # og:image is sometimes relative ("/img/x.jpg"): resolve it against the page
        image_url = urljoin(url, page.image_url) if page.image_url else None
        draft.thumbnail_path = self._thumbnail(image_url)
        return draft


def build_pipeline(settings: Settings) -> Pipeline:
    """Wire the real fetcher, Claude, on-screen text (if ffmpeg is installed) and
    transcription (if a key is set)."""
    transcriber = (
        OpenAITranscriber(settings.transcribe_api_key, settings.transcribe_model)
        if settings.transcribe_api_key
        else None
    )
    ffmpeg = frames_mod.find_ffmpeg()
    return Pipeline(
        frames=FfmpegFrames(ffmpeg) if ffmpeg else None,
        fetcher=PostFetcher(cookies=settings.ytdlp_cookies),
        extractor=ClaudeExtractor(
            settings.anthropic_api_key, settings.claude_model, effort=settings.claude_effort
        ),
        transcriber=transcriber,
        thumbnails_dir=settings.thumbnails_dir,
        work_dir=settings.work_dir,
    )
