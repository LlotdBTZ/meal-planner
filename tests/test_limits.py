"""Request bodies too big for the Pi are refused before they're read (#161 review)."""

import pytest
from fastapi.testclient import TestClient

from app import jobs, limits
from app.config import get_settings
from app.main import create_app

JPEG = b"\xff\xd8\xff\xe0 a small photo"


@pytest.mark.parametrize(
    ("method", "path", "length", "chunked", "expected"),
    [
        ("GET", "/", None, False, None),
        ("GET", "/", "999999999", False, None),
        ("POST", "/week/clear", None, False, None),  # no body at all
        ("POST", "/week/clear", "0", False, None),
        ("POST", "/week/clear", str(limits.MAX_FORM_BYTES), False, None),
        ("POST", "/week/clear", str(limits.MAX_FORM_BYTES + 1), False, (413, limits.TOO_BIG_FORM)),
        ("POST", "/api/jobs", str(limits.MAX_JOB_BYTES), False, None),
        ("POST", "/api/jobs", str(limits.MAX_JOB_BYTES + 1), False, (413, limits.TOO_BIG)),
        ("post", "/api/jobs", None, True, (411, limits.NO_LENGTH)),
        ("POST", "/api/jobs", "lots", False, (400, limits.NO_LENGTH)),
    ],
)
def test_body_problem(method, path, length, chunked, expected):
    assert limits.body_problem(method, path, length, chunked) == expected


def test_job_limit_fits_four_photos_at_their_cap_and_the_text():
    assert limits.MAX_JOB_BYTES > jobs.MAX_PHOTOS * jobs.MAX_PHOTO_BYTES + jobs.MAX_SOURCE_CHARS


@pytest.fixture
def client(tmp_path):
    settings = get_settings({"DATA_DIR": str(tmp_path)})
    with TestClient(create_app(settings, runner=lambda s, o, p=(): None)) as c:
        yield c


def test_an_oversized_upload_is_refused_in_plain_english(client, monkeypatch):
    monkeypatch.setattr(limits, "MAX_JOB_BYTES", 1000)
    files = [("photos", ("photo-1.jpg", JPEG + b"x" * 2000, "image/jpeg"))]
    resp = client.post("/api/jobs", data={"source": ""}, files=files)
    assert resp.status_code == 413
    assert resp.json() == {"detail": limits.TOO_BIG}


def test_a_chunked_upload_is_refused(client):
    resp = client.post("/api/jobs", content=iter([b"source=x"]))
    assert resp.status_code == 411


def test_a_page_form_that_is_too_big_gets_plain_text(client, monkeypatch):
    monkeypatch.setattr(limits, "MAX_FORM_BYTES", 10)
    resp = client.post("/week/clear", data={"x": "y" * 100})
    assert resp.status_code == 413
    assert resp.text == limits.TOO_BIG_FORM
