"""Still frames from a video (and shrunk photo-post photos), so Claude can read
recipe text shown on screen.

Uses the system ffmpeg (apt package), kept behind a small protocol like
transcription so tests never need it.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from app.extraction.schema import ExtractionError

log = logging.getLogger(__name__)

MAX_FRAMES = 20  # ~1,200 input tokens each at 720 px wide
MIN_INTERVAL_S = 2.0  # on-screen text usually stays up at least this long
FRAME_WIDTH = 720  # readable text, small upload
FFMPEG_TIMEOUT_S = 180  # a Pi 3 decodes slowly; don't hang the only worker forever

READ_ERROR = "Couldn't read the video. Paste the ingredients instead."


PHOTOS_ERROR = "Couldn't read the photos. Paste the ingredients instead."


class FrameExtractor(Protocol):
    def extract_frames(self, video: Path, out_dir: Path, duration: float | None) -> list[Path]: ...

    def shrink_images(self, paths: list[Path], out_dir: Path) -> list[Path]: ...


def frame_interval(duration: float | None, max_frames: int = MAX_FRAMES) -> float:
    """Seconds between frames: spread over the whole video, never closer than 2 s."""
    if not duration or duration <= 0:
        return MIN_INTERVAL_S
    return max(MIN_INTERVAL_S, duration / max_frames)


def find_ffmpeg() -> str | None:
    return shutil.which("ffmpeg")


class FfmpegFrames:
    def __init__(self, ffmpeg: str, run: Callable[..., Any] = subprocess.run) -> None:
        self.ffmpeg = ffmpeg
        self.run = run

    def extract_frames(self, video: Path, out_dir: Path, duration: float | None) -> list[Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        interval = frame_interval(duration)
        # Keyframes only, at least `interval` apart: decoding every frame of a 720p
        # clip is slow on a Pi 3 and uses memory inside the service's MemoryMax.
        pick = f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{interval:.2f})'"
        cmd = [
            self.ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-threads",
            "2",  # leave the Pi's other cores for the web app
            "-skip_frame",
            "nokey",
            "-i",
            str(video),
            "-vf",
            f"{pick},scale='min({FRAME_WIDTH},iw)':-2",
            "-fps_mode",
            "vfr",
            "-frames:v",
            str(MAX_FRAMES),
            "-q:v",
            "5",
            str(out_dir / "frame-%03d.jpg"),
        ]
        try:
            # Safe: an argument list (no shell), ffmpeg's full path from shutil.which,
            # and file paths this app created in its own work directory.
            self.run(cmd, check=True, timeout=FFMPEG_TIMEOUT_S, capture_output=True)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as e:
            raise ExtractionError(READ_ERROR) from e
        paths = sorted(out_dir.glob("frame-*.jpg"))
        if not paths:
            raise ExtractionError(READ_ERROR)
        return paths

    def shrink_images(self, paths: list[Path], out_dir: Path) -> list[Path]:
        """Copies of photos at most FRAME_WIDTH wide, as JPEG, in the same order.

        A photo ffmpeg can't read is skipped; none at all is an error.
        """
        out_dir.mkdir(parents=True, exist_ok=True)
        small: list[Path] = []
        for path in paths:
            target = out_dir / f"{path.stem}.jpg"
            cmd = [
                self.ffmpeg,
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(path),
                "-vf",
                f"scale='min({FRAME_WIDTH},iw)':-2",
                "-frames:v",
                "1",
                "-q:v",
                "5",
                str(target),
            ]
            try:
                # Safe for the same reasons as extract_frames: no shell, our own paths.
                self.run(cmd, check=True, timeout=FFMPEG_TIMEOUT_S, capture_output=True)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
                log.warning("Couldn't shrink the photo %s", path.name, exc_info=True)
                continue
            if target.is_file():
                small.append(target)
        if not small:
            raise ExtractionError(PHOTOS_ERROR)
        return small
