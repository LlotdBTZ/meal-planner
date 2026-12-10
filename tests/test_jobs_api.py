import time

import pytest
from fastapi.testclient import TestClient

from app import db, jobs
from app.config import get_settings
from app.extraction.schema import ExtractionError, RecipeDraft
from app.main import create_app
from app.recipes import Ingredient

FOUND = RecipeDraft(found_recipe=True, name="Soup", ingredients=[Ingredient(item="stock")])


def runner(source, on_stage, photos=()):
    on_stage("Reading your text…")
    if source == "fail":
        raise ExtractionError("No recipe found in that text.")
    return FOUND


@pytest.fixture
def client(tmp_path):
    settings = get_settings(
        {"DATA_DIR": str(tmp_path), "APP_PASSWORD": "pw", "SESSION_SECRET": "s"}
    )
    with TestClient(create_app(settings, runner=runner), follow_redirects=False) as c:
        c.post("/login", data={"password": "pw"})
        yield c


def poll(client, job_id, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get(f"/api/jobs/{job_id}").json()
        if body["status"] in ("done", "failed"):
            return body
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_create_and_poll_successful_job(client):
    resp = client.post("/api/jobs", data={"source": "2 cups stock"})
    assert resp.status_code == 201
    body = poll(client, resp.json()["id"])
    assert body["status"] == "done"
    assert body["stage"] == "Reading your text…"
    assert body["error"] is None
    assert body["result"]["name"] == "Soup"
    assert body["result"]["ingredients"][0]["item"] == "stock"


def test_failed_job_reports_message(client):
    job_id = client.post("/api/jobs", data={"source": "fail"}).json()["id"]
    body = poll(client, job_id)
    assert (body["status"], body["error"], body["result"]) == (
        "failed",
        "No recipe found in that text.",
        None,
    )


def test_empty_source_is_rejected(client):
    resp = client.post("/api/jobs", data={"source": "  "})
    assert resp.status_code == 400
    assert "Paste a link" in resp.json()["detail"]


def test_unknown_job_is_404(client):
    assert client.get("/api/jobs/999").status_code == 404


def test_jobs_api_requires_login(tmp_path):
    settings = get_settings({"DATA_DIR": str(tmp_path), "APP_PASSWORD": "pw"})
    with TestClient(create_app(settings, runner=runner)) as c:
        assert c.post("/api/jobs", data={"source": "x"}).status_code == 401
        assert c.get("/api/jobs/1").status_code == 401


def test_startup_fails_jobs_interrupted_by_restart(tmp_path):
    settings = get_settings({"DATA_DIR": str(tmp_path)})
    conn = db.connect(settings.db_path)
    db.migrate(conn)
    stuck = jobs.create_job(conn, "x")
    create_app(settings, runner=runner).state.jobs.stop()
    assert jobs.get_job(conn, stuck).status == "failed"


def test_unexpected_errors_are_not_echoed_to_the_client(tmp_path):
    settings = get_settings(
        {"DATA_DIR": str(tmp_path), "APP_PASSWORD": "pw", "SESSION_SECRET": "s"}
    )
    app = create_app(settings, runner=runner)
    with TestClient(app, raise_server_exceptions=False) as c:
        c.post("/login", data={"password": "pw"})

        def broken_submit(conn, source):
            raise ValueError("internal detail: /var/lib/secret-path")

        app.state.jobs.submit = broken_submit
        resp = c.post("/api/jobs", data={"source": "hello"})
    assert resp.status_code == 500
    assert "internal detail" not in resp.text


def test_input_errors_are_shown_plainly(client):
    resp = client.post("/api/jobs", data={"source": "   "})
    assert resp.status_code == 400
    assert resp.json()["detail"] == "Paste a link or some recipe text first."


# --- Photos of a recipe (design 6.2.3) ---------------------------------------------------
JPEG = b"\xff\xd8\xff\xe0 a small photo"


def photo_files(count, body=JPEG):
    return [("photos", (f"photo-{n}.jpg", body, "image/jpeg")) for n in range(count)]


def test_photos_start_a_job_without_text(client):
    resp = client.post("/api/jobs", data={"source": ""}, files=photo_files(2))
    assert resp.status_code == 201
    assert poll(client, resp.json()["id"])["status"] == "done"


@pytest.mark.parametrize(
    ("files", "message"),
    [
        (photo_files(5), "at most 4 photos"),
        (photo_files(1, b"GIF89a"), "couldn't be read"),
        (photo_files(1, JPEG + b"x" * jobs.MAX_PHOTO_BYTES), "too big"),
    ],
)
def test_bad_photos_are_refused_in_plain_english(client, files, message):
    resp = client.post("/api/jobs", data={"source": ""}, files=files)
    assert resp.status_code == 400
    assert message in resp.json()["detail"]


def test_startup_clears_photos_left_by_a_restart(tmp_path):
    left = tmp_path / "work" / "uploads" / "job-7"
    left.mkdir(parents=True)
    (left / "1.jpg").write_bytes(JPEG)
    settings = get_settings({"DATA_DIR": str(tmp_path)})
    create_app(settings, runner=runner).state.jobs.stop()
    assert not left.exists()
