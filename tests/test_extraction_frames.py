import shutil
import subprocess

import pytest

from app.extraction import frames
from app.extraction.frames import FfmpegFrames, frame_interval
from app.extraction.schema import ExtractionError
from tests.ffmpeg_helpers import require_real_ffmpeg


class FakeRun:
    """Stands in for subprocess.run: records the command, writes N frames."""

    def __init__(self, n_frames=3, error=None):
        self.n_frames, self.error, self.calls = n_frames, error, []

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        if self.error:
            raise self.error
        out_pattern = cmd[-1]
        for i in range(1, self.n_frames + 1):
            with open(out_pattern.replace("%03d", f"{i:03d}"), "wb") as fh:
                fh.write(b"jpeg")
        return subprocess.CompletedProcess(cmd, 0)


@pytest.mark.parametrize(
    "duration, expected",
    [
        (None, 2.0),  # unknown length: one frame every 2 s
        (0, 2.0),
        (15, 2.0),  # short clip: never closer than 2 s apart
        (100, 5.0),  # long clip: spread MAX_FRAMES over the whole video
    ],
)
def test_frame_interval(duration, expected):
    assert frame_interval(duration) == expected


def test_extract_frames_runs_ffmpeg_and_returns_frames_in_order(tmp_path):
    run = FakeRun(n_frames=3)
    video = tmp_path / "video.mp4"
    out = tmp_path / "frames"
    paths = FfmpegFrames("/usr/bin/ffmpeg", run=run).extract_frames(video, out, duration=100)
    assert paths == [out / "frame-001.jpg", out / "frame-002.jpg", out / "frame-003.jpg"]

    [(cmd, kwargs)] = run.calls
    assert cmd[0] == "/usr/bin/ffmpeg"
    assert cmd[cmd.index("-i") + 1] == str(video)
    assert "gte(t-prev_selected_t,5.00)" in cmd[cmd.index("-vf") + 1]  # every 5 s
    assert cmd[cmd.index("-skip_frame") + 1] == "nokey"  # decode keyframes only
    assert cmd.index("-skip_frame") < cmd.index("-i")  # a decoder (input) option
    assert cmd[cmd.index("-frames:v") + 1] == str(frames.MAX_FRAMES)
    assert "-nostdin" in cmd
    assert kwargs["check"] is True and kwargs["timeout"] > 0
    assert "shell" not in kwargs


@pytest.mark.parametrize(
    "error",
    [
        subprocess.CalledProcessError(1, "ffmpeg"),
        subprocess.TimeoutExpired("ffmpeg", 1),
        OSError("no such file"),
    ],
)
def test_ffmpeg_failures_are_friendly(tmp_path, error):
    with pytest.raises(ExtractionError, match="Couldn't read the video"):
        FfmpegFrames("ffmpeg", run=FakeRun(error=error)).extract_frames(
            tmp_path / "v.mp4", tmp_path / "f", None
        )


def test_no_frames_is_an_error(tmp_path):
    with pytest.raises(ExtractionError, match="Couldn't read the video"):
        FfmpegFrames("ffmpeg", run=FakeRun(n_frames=0)).extract_frames(
            tmp_path / "v.mp4", tmp_path / "f", None
        )


def test_find_ffmpeg(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    assert frames.find_ffmpeg() == "/usr/bin/ffmpeg"
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert frames.find_ffmpeg() is None


@pytest.fixture
def real_ffmpeg():
    return require_real_ffmpeg()


def test_require_real_ffmpeg_returns_the_path_when_installed():
    assert require_real_ffmpeg(lambda name: "/usr/bin/ffmpeg", {}) == "/usr/bin/ffmpeg"


def test_require_real_ffmpeg_skips_when_missing():
    with pytest.raises(pytest.skip.Exception):
        require_real_ffmpeg(lambda name: None, {})


def test_require_real_ffmpeg_fails_when_missing_but_required():
    # CI sets REQUIRE_FFMPEG on the job that installs it, so a lost install
    # fails the run instead of quietly skipping the real-ffmpeg tests.
    with pytest.raises(pytest.fail.Exception, match="REQUIRE_FFMPEG"):
        require_real_ffmpeg(lambda name: None, {"REQUIRE_FFMPEG": "1"})


def test_real_ffmpeg_extracts_frames(tmp_path, real_ffmpeg):
    # Only runs where ffmpeg exists (e.g. the Pi); makes a 6 s test clip locally.
    ffmpeg = real_ffmpeg
    video = tmp_path / "clip.mp4"
    subprocess.run(  # noqa: S603 - test-only, fixed arguments
        [ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=6:size=320x240"]
        + ["-g", "25", "-pix_fmt", "yuv420p", str(video)],  # a keyframe every second
        check=True,
    )
    paths = FfmpegFrames(ffmpeg).extract_frames(video, tmp_path / "f", duration=6)
    assert 2 <= len(paths) <= 4 and all(p.stat().st_size > 0 for p in paths)


class PerImageRun:
    """subprocess.run stand-in for shrink_images: fails for inputs named in `bad`."""

    def __init__(self, bad=()):
        self.bad, self.calls = set(bad), []

    def __call__(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))
        source = cmd[cmd.index("-i") + 1]
        if any(source.endswith(b) for b in self.bad):
            raise subprocess.CalledProcessError(1, "ffmpeg")
        with open(cmd[-1], "wb") as fh:
            fh.write(b"small")
        return subprocess.CompletedProcess(cmd, 0)


def test_shrink_images_scales_each_photo_to_frame_width(tmp_path):
    photos = [tmp_path / "photo-001.jpg", tmp_path / "photo-002.jpg"]
    for p in photos:
        p.write_bytes(b"big")
    run = PerImageRun()
    out = FfmpegFrames("/usr/bin/ffmpeg", run=run).shrink_images(photos, tmp_path / "small")
    assert [p.name for p in out] == ["photo-001.jpg", "photo-002.jpg"]
    assert all(p.parent == tmp_path / "small" and p.read_bytes() == b"small" for p in out)
    cmd, kwargs = run.calls[0]
    assert cmd[0] == "/usr/bin/ffmpeg" and "-nostdin" in cmd
    assert f"scale='min({frames.FRAME_WIDTH},iw)':-2" in cmd[cmd.index("-vf") + 1]
    assert kwargs["check"] is True and kwargs["timeout"] > 0 and "shell" not in kwargs


def test_shrink_images_skips_a_bad_photo(tmp_path):
    photos = [tmp_path / "photo-001.jpg", tmp_path / "photo-002.jpg"]
    for p in photos:
        p.write_bytes(b"x")
    run = PerImageRun(bad=["photo-001.jpg"])
    out = FfmpegFrames("ffmpeg", run=run).shrink_images(photos, tmp_path / "small")
    assert [p.name for p in out] == ["photo-002.jpg"]


def test_shrink_images_with_no_usable_photo_is_an_error(tmp_path):
    photo = tmp_path / "photo-001.jpg"
    photo.write_bytes(b"x")
    run = PerImageRun(bad=["photo-001.jpg"])
    with pytest.raises(ExtractionError, match="Couldn't read the photos"):
        FfmpegFrames("ffmpeg", run=run).shrink_images([photo], tmp_path / "small")


def test_real_ffmpeg_shrinks_a_photo(tmp_path, real_ffmpeg):
    ffmpeg = real_ffmpeg
    big = tmp_path / "photo-001.jpg"
    subprocess.run(  # noqa: S603 - test-only, fixed arguments
        [ffmpeg, "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=2160x2880"]
        + ["-frames:v", "1", str(big)],
        check=True,
    )
    [small] = FfmpegFrames(ffmpeg).shrink_images([big], tmp_path / "small")
    assert 0 < small.stat().st_size < big.stat().st_size
