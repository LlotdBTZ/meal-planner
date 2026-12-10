import json
import os
import sqlite3
import threading
import time

import pytest

from app import db, jobs, recipes
from app.extraction.schema import ExtractionError, RecipeDraft
from app.recipes import Ingredient, Recipe

FOUND = RecipeDraft(found_recipe=True, name="Soup", ingredients=[Ingredient(item="stock")])


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "t.db"
    conn = db.connect(path)
    db.migrate(conn)
    conn.close()
    return path


@pytest.fixture
def conn(db_path):
    c = db.connect(db_path)
    yield c
    c.close()


def ok_runner(source, on_stage, photos=()):
    on_stage("Reading the caption…")
    return RecipeDraft.from_dict(FOUND.to_dict())


def test_create_and_get(conn):
    jid = jobs.create_job(conn, "https://www.tiktok.com/x")
    job = jobs.get_job(conn, jid)
    assert (job.id, job.status, job.stage, job.result, job.error) == (
        jid,
        "queued",
        None,
        None,
        None,
    )
    assert job.source == "https://www.tiktok.com/x"
    assert jobs.get_job(conn, 999) is None


def test_create_rejects_empty_and_huge_input(conn):
    with pytest.raises(ValueError):
        jobs.create_job(conn, "  ")
    with pytest.raises(ValueError):
        jobs.create_job(conn, "x" * (jobs.MAX_SOURCE_CHARS + 1))


def test_run_job_success_records_stage_and_result(db_path, conn):
    worker = jobs.JobWorker(db_path, ok_runner)
    jid = jobs.create_job(conn, "https://www.tiktok.com/x")
    worker.run_job(jid)
    job = jobs.get_job(conn, jid)
    assert job.status == "done"
    assert job.stage == "Reading the caption…"
    assert job.result == FOUND
    assert job.error is None


def test_stage_is_visible_while_running(db_path, conn):
    seen = []

    def runner(source, on_stage, photos=()):
        on_stage("Listening to the video…")
        seen.append(jobs.get_job(conn, jid))
        return FOUND

    jid = jobs.create_job(conn, "x")
    jobs.JobWorker(db_path, runner).run_job(jid)
    assert seen[0].status == "running"
    assert seen[0].stage == "Listening to the video…"


def test_extraction_error_message_is_recorded(db_path, conn):
    def runner(source, on_stage, photos=()):
        raise ExtractionError("This post needs a login.")

    jid = jobs.create_job(conn, "x")
    jobs.JobWorker(db_path, runner).run_job(jid)
    job = jobs.get_job(conn, jid)
    assert (job.status, job.error, job.result) == ("failed", "This post needs a login.", None)


def test_unexpected_error_gets_generic_message(db_path, conn):
    def runner(source, on_stage, photos=()):
        raise RuntimeError("secret internals")

    jid = jobs.create_job(conn, "x")
    jobs.JobWorker(db_path, runner).run_job(jid)
    job = jobs.get_job(conn, jid)
    assert job.status == "failed"
    assert "secret" not in job.error
    assert "went wrong" in job.error


def test_recover_marks_unfinished_jobs_failed(conn):
    queued = jobs.create_job(conn, "a")
    running = jobs.create_job(conn, "b")
    conn.execute("UPDATE extraction_jobs SET status='running' WHERE id=?", (running,))
    done = jobs.create_job(conn, "c")
    conn.execute("UPDATE extraction_jobs SET status='done' WHERE id=?", (done,))
    jobs.recover_interrupted(conn)
    assert jobs.get_job(conn, queued).status == "failed"
    assert "restarted" in jobs.get_job(conn, running).error
    assert jobs.get_job(conn, done).status == "done"


def test_prune_old_jobs(conn):
    old = jobs.create_job(conn, "old")
    conn.execute(
        "UPDATE extraction_jobs SET created_at='2000-01-01T00:00:00+00:00' WHERE id=?", (old,)
    )
    new = jobs.create_job(conn, "new")
    jobs.prune_old_jobs(conn, days=7)
    assert jobs.get_job(conn, old) is None
    assert jobs.get_job(conn, new) is not None


def wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_worker_thread_processes_jobs_one_at_a_time(db_path, conn):
    active, max_active, lock = [0], [0], threading.Lock()

    def runner(source, on_stage, photos=()):
        with lock:
            active[0] += 1
            max_active[0] = max(max_active[0], active[0])
        time.sleep(0.05)
        with lock:
            active[0] -= 1
        return FOUND

    worker = jobs.JobWorker(db_path, runner)
    worker.start()
    try:
        ids = [worker.submit(conn, f"https://x/{i}") for i in range(3)]
        assert wait_for(lambda: all(jobs.get_job(conn, i).status == "done" for i in ids))
        assert max_active[0] == 1
    finally:
        worker.stop()
    assert not worker.is_alive()


def test_worker_survives_a_crashing_job(db_path, conn):
    calls = []

    def runner(source, on_stage, photos=()):
        calls.append(source)
        if source == "boom":
            raise RuntimeError("x")
        return FOUND

    worker = jobs.JobWorker(db_path, runner)
    worker.start()
    try:
        bad = worker.submit(conn, "boom")
        good = worker.submit(conn, "fine")
        assert wait_for(lambda: jobs.get_job(conn, good).status == "done")
        assert jobs.get_job(conn, bad).status == "failed"
    finally:
        worker.stop()


def test_stop_closes_the_worker_connection(tmp_path):
    path = tmp_path / "t.db"
    conn = db.connect(path)
    db.migrate(conn)
    worker = jobs.JobWorker(path, lambda source, on_stage, photos=(): None)
    worker.start()
    worker.submit(conn, "hello")
    worker.stop()
    conn.close()
    assert worker._conn is None


# --- photos from imports that were never saved ---------------------------------------

DAY = 24 * 60 * 60


def _photo(folder, name, age_days):
    folder.mkdir(exist_ok=True)
    path = folder / name
    path.write_bytes(b"jpg")
    when = time.time() - age_days * DAY
    os.utime(path, (when, when))
    return path


def test_unused_photos_are_deleted_once_old(conn, tmp_path):
    # Bug: a photo downloaded for an import that was never saved stayed on the Pi's SD
    # card forever; old jobs were deleted, but not their photos (up to 5MB each).
    thumbs = tmp_path / "thumbnails"
    in_recipe = _photo(thumbs, "a" * 32 + ".jpg", 30)
    in_job = _photo(thumbs, "b" * 32 + ".png", 30)
    unused_old = _photo(thumbs, "c" * 32 + ".webp", 8)
    unused_new = _photo(thumbs, "d" * 32 + ".jpg", 1)  # a running job may have just saved it
    not_ours = _photo(thumbs, "notes.txt", 30)
    recipes.create_recipe(conn, Recipe(name="Soup", thumbnail_path=in_recipe.name, ingredients=[]))
    draft = RecipeDraft(found_recipe=True, name="Stew", thumbnail_path=in_job.name)
    jid = jobs.create_job(conn, "x")
    conn.execute(
        "UPDATE extraction_jobs SET status='done', result_json=? WHERE id=?",
        (json.dumps(draft.to_dict()), jid),
    )

    removed = jobs.prune_unused_thumbnails(conn, thumbs, days=7)

    assert removed == [unused_old.name]
    assert not unused_old.exists()
    assert all(p.exists() for p in (in_recipe, in_job, unused_new, not_ours))


def test_unused_photo_cleanup_without_a_photo_folder(conn, tmp_path):
    assert jobs.prune_unused_thumbnails(conn, tmp_path / "missing") == []


def test_app_start_prunes_old_jobs_then_their_photos(tmp_path):
    from app.config import get_settings
    from app.main import create_app

    settings = get_settings(
        {"DATA_DIR": str(tmp_path), "APP_PASSWORD": "pw", "SESSION_SECRET": "s"}
    )
    c = db.connect(settings.db_path)
    db.migrate(c)
    photo = _photo(settings.thumbnails_dir, "e" * 32 + ".jpg", 30)
    draft = RecipeDraft(found_recipe=True, name="Stew", thumbnail_path=photo.name)
    jid = jobs.create_job(c, "x")
    c.execute(
        "UPDATE extraction_jobs SET status='done', result_json=?, "
        "created_at='2000-01-01T00:00:00+00:00' WHERE id=?",
        (json.dumps(draft.to_dict()), jid),
    )
    c.close()
    app = create_app(settings, runner=ok_runner)
    app.state.jobs.stop()
    assert not photo.exists(), "the job is pruned first, so its photo is no longer in use"


# --- how long each step took (in the journal, to find what's slow) ---------------------


class FakeClock:
    def __init__(self, *times):
        self.times = list(times)

    def __call__(self):
        return self.times.pop(0)


def test_stage_timer_logs_each_step_and_the_total(caplog):
    caplog.set_level("INFO", logger="app.jobs")
    timer = jobs.StageTimer(7, clock=FakeClock(100.0, 100.5, 141.5, 166.0))
    timer.stage("Reading the caption…")
    timer.stage("Listening to the video…")
    timer.finish("done")
    assert [r.getMessage() for r in caplog.records] == [
        "Job 7: Reading the caption… took 41.0 s",
        "Job 7: Listening to the video… took 24.5 s",
        "Job 7 done in 66.0 s",
    ]


def test_stage_timer_without_steps_logs_only_the_total(caplog):
    caplog.set_level("INFO", logger="app.jobs")
    timer = jobs.StageTimer(3, clock=FakeClock(10.0, 12.25))
    timer.finish("failed")
    assert [r.getMessage() for r in caplog.records] == ["Job 3 failed in 2.2 s"]


def test_run_job_logs_step_times(db_path, conn, caplog):
    caplog.set_level("INFO", logger="app.jobs")
    worker = jobs.JobWorker(db_path, ok_runner)
    jid = jobs.create_job(conn, "https://www.tiktok.com/x")
    worker.run_job(jid)
    messages = [r.getMessage() for r in caplog.records]
    assert any(m.startswith(f"Job {jid}: Reading the caption… took ") for m in messages)
    assert any(m.startswith(f"Job {jid} done in ") for m in messages)


def test_run_job_logs_the_time_of_a_failed_job(db_path, conn, caplog):
    caplog.set_level("INFO", logger="app.jobs")

    def failing(source, on_stage, photos=()):
        on_stage("Fetching the post…")
        raise ExtractionError("nope")

    worker = jobs.JobWorker(db_path, failing)
    jid = jobs.create_job(conn, "https://www.tiktok.com/x")
    worker.run_job(jid)
    messages = [r.getMessage() for r in caplog.records]
    assert any(m.startswith(f"Job {jid}: Fetching the post… took ") for m in messages)
    assert any(m.startswith(f"Job {jid} failed in ") for m in messages)


# --- Photos of a recipe (design 6.2.3) ---------------------------------------------------
JPEG = b"\xff\xd8\xff\xe0 a small photo"


def test_check_photos_accepts_up_to_four_small_jpegs():
    jobs.check_photos([])
    jobs.check_photos([JPEG] * jobs.MAX_PHOTOS)


@pytest.mark.parametrize(
    ("photos", "message"),
    [
        ([JPEG] * (jobs.MAX_PHOTOS + 1), "at most 4 photos"),
        ([JPEG, b"\x89PNG\r\n\x1a\n"], "couldn't be read"),
        ([b""], "couldn't be read"),
        ([JPEG + b"x" * jobs.MAX_PHOTO_BYTES], "too big"),
    ],
)
def test_check_photos_refuses(photos, message):
    with pytest.raises(jobs.JobInputError, match=message):
        jobs.check_photos(photos)


def test_photos_job_needs_no_text(conn):
    jid = jobs.create_job(conn, "  ", has_photos=True)
    assert jobs.get_job(conn, jid).source == ""


def test_photos_reach_the_runner_in_order_and_are_deleted(db_path, conn, tmp_path):
    seen = []

    def runner(source, on_stage, photos=()):
        seen.append((source, [p.read_bytes() for p in photos]))
        return RecipeDraft.from_dict(FOUND.to_dict())

    uploads = tmp_path / "uploads"
    worker = jobs.JobWorker(db_path, runner, uploads)
    # 10 photos would sort 1, 10, 2 as text; only 4 are allowed, but keep the order honest.
    photos = [JPEG + bytes([n]) for n in range(1, 5)]
    jid = worker.submit(conn, " serves 6 ", photos)
    assert sorted(p.name for p in (uploads / f"job-{jid}").iterdir()) == [
        "1.jpg",
        "2.jpg",
        "3.jpg",
        "4.jpg",
    ]
    worker.run_job(jid)
    assert seen == [("serves 6", photos)]
    assert jobs.get_job(conn, jid).status == "done"
    assert not (uploads / f"job-{jid}").exists()


def test_photos_are_deleted_when_the_job_fails(db_path, conn, tmp_path):
    def runner(source, on_stage, photos=()):
        raise ExtractionError("Couldn't find a recipe in these photos.")

    uploads = tmp_path / "uploads"
    worker = jobs.JobWorker(db_path, runner, uploads)
    jid = worker.submit(conn, "", [JPEG])
    worker.run_job(jid)
    assert jobs.get_job(conn, jid).status == "failed"
    assert not (uploads / f"job-{jid}").exists()


def test_text_job_gets_no_photos(db_path, conn, tmp_path):
    seen = []

    def runner(source, on_stage, photos=()):
        seen.append(list(photos))
        return RecipeDraft.from_dict(FOUND.to_dict())

    worker = jobs.JobWorker(db_path, runner, tmp_path / "uploads")
    worker.run_job(worker.submit(conn, "2 cups stock"))
    assert seen == [[]]


def test_bad_photos_make_no_job(db_path, conn, tmp_path):
    worker = jobs.JobWorker(db_path, ok_runner, tmp_path / "uploads")
    with pytest.raises(jobs.JobInputError):
        worker.submit(conn, "", [b"not a jpeg"])
    with pytest.raises(jobs.JobInputError):
        worker.submit(conn, "", [])  # no text and no photos
    assert conn.execute("SELECT COUNT(*) FROM extraction_jobs").fetchone()[0] == 0


def test_photos_that_cant_be_saved_make_no_job(db_path, conn, tmp_path):
    uploads = tmp_path / "uploads"
    uploads.write_text("a file where the folder should be")
    worker = jobs.JobWorker(db_path, ok_runner, uploads)
    with pytest.raises(OSError):
        worker.submit(conn, "", [JPEG])
    assert conn.execute("SELECT COUNT(*) FROM extraction_jobs").fetchone()[0] == 0
    assert worker._queue.empty()


def test_clear_uploads(tmp_path):
    uploads = tmp_path / "uploads"
    (uploads / "job-3").mkdir(parents=True)
    (uploads / "job-3" / "1.jpg").write_bytes(JPEG)
    jobs.clear_uploads(uploads)
    assert not uploads.exists()
    jobs.clear_uploads(uploads)  # nothing there is fine


def test_photos_are_deleted_even_if_the_job_never_starts(db_path, conn, tmp_path, monkeypatch):
    # Code review of #161: marking the job running can fail (database locked), and a
    # job can vanish (pruned) before it runs; neither may leave its photos on disk.
    uploads = tmp_path / "uploads"
    worker = jobs.JobWorker(db_path, ok_runner, uploads)
    gone = worker.submit(conn, "", [JPEG])
    conn.execute("DELETE FROM extraction_jobs WHERE id = ?", (gone,))
    worker.run_job(gone)
    assert not (uploads / f"job-{gone}").exists()

    locked = worker.submit(conn, "", [JPEG])

    def locked_update(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(jobs, "_update", locked_update)
    with pytest.raises(sqlite3.OperationalError):
        worker.run_job(locked)
    assert not (uploads / f"job-{locked}").exists()
