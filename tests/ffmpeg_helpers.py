from __future__ import annotations

import os
import shutil
from collections.abc import Callable, Mapping

import pytest


def require_real_ffmpeg(
    which: Callable[[str], str | None] = shutil.which,
    environ: Mapping[str, str] = os.environ,
) -> str:
    """Path to the system ffmpeg; skips the test without it.

    With REQUIRE_FFMPEG set (CI's job that installs ffmpeg), a missing ffmpeg
    fails instead, so the real-ffmpeg tests can't quietly stop running.
    """
    ffmpeg = which("ffmpeg")
    if ffmpeg:
        return ffmpeg
    if environ.get("REQUIRE_FFMPEG"):
        pytest.fail("REQUIRE_FFMPEG is set but ffmpeg isn't installed")
    pytest.skip("ffmpeg not installed")
