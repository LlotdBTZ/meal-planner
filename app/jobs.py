"""Background extraction jobs.

Extraction can take ~10–60s on the Pi, so the Add page creates a job and polls
it. One worker thread runs jobs one at a time (the Pi has 1GB RAM). The worker
uses its own SQLite connection; WAL mode lets it write while pages read.
"""

from __future__ import annotations

import json
import logging
import queue
import shutil
import sqlite3
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app import db
from app.editor import safe_thumbnail
from app.extraction.schema import ExtractionError, RecipeDraft

log = logging.getLogger(__name__)

MAX_SOURCE_CHARS = 20_000
GENERIC_ERROR = "Something went wrong reading this recipe. Try again, or paste the text instead."
RESTARTED_ERROR = "The app restarted while reading this. Try again."


class JobInputError(ValueError):
    """Bad user input for a new job. The message is plain English, safe to show."""


# Photos of a recipe (design 6.2.3). The browser shrinks them to ~200-500 KB JPEGs
# before upload, so 3 MB leaves plenty of room without letting a phone's full-size
# photo through.
MAX_PHOTOS = 4
MAX_PHOTO_BYTES = 3 * 1024 * 1024
_JPEG_START = b"\xff\xd8\xff"

# (source, on_stage, photos): photos are the job's uploaded JPEGs, in order, or none.
Runner = Callable[[str, Callable[[str], None], Sequence[Path]], RecipeDraft]


def check_photos(photos: Sequence[bytes]) -> None:
    """Raise JobInputError unless these are at most MAX_PHOTOS small JPEGs."""
    if len(photos) > MAX_PHOTOS:
        raise JobInputError(f"Choose at most {MAX_PHOTOS} photos.")
    for photo in photos:
        if not photo.startswith(_JPEG_START):
            raise JobInputError("That photo couldn't be read. Try taking it again.")
        if len(photo) > MAX_PHOTO_BYTES:
            raise JobInputError("That photo is too big. Try taking it again.")


def clear_uploads(uploads_dir: Path) -> None:
    """Delete photos left by jobs a restart interrupted (they're marked failed)."""
    shutil.rmtree(uploads_dir, ignore_errors=True)


@dataclass
class Job:
    id: int
    source: str
    status: str  # queued | running | done | failed
    stage: str | None
    result: RecipeDraft | None
    error: str | None
    created_at: str
    updated_at: str
    saved_recipe_id: int | None = None


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def create_job(conn: sqlite3.Connection, source: str, *, has_photos: bool = False) -> int:
    """A queued job. With photos, the source is an optional note and may be empty."""
    source = source.strip()
    if not source and not has_photos:
        raise JobInputError("Paste a link or some recipe text first.")
    if len(source) > MAX_SOURCE_CHARS:
        raise JobInputError("That's too much text. Paste just the recipe part.")
    now = _now()
    cur = conn.execute(
        """INSERT INTO extraction_jobs (url_or_text, status, created_at, updated_at)
           VALUES (?, 'queued', ?, ?)""",
        (source, now, now),
    )
    if cur.lastrowid is None:  # never happens for a plain INSERT; keeps the type honest
        raise RuntimeError("SQLite did not return the new job's id")
    return cur.lastrowid


def get_job(conn: sqlite3.Connection, job_id: int) -> Job | None:
    row = conn.execute("SELECT * FROM extraction_jobs WHERE id = ?", (job_id,)).fetchone()
    if not row:
        return None
    result = RecipeDraft.from_dict(json.loads(row["result_json"])) if row["result_json"] else None
    return Job(
        id=row["id"],
        source=row["url_or_text"],
        status=row["status"],
        stage=row["stage"],
        result=result,
        error=row["error"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        saved_recipe_id=row["saved_recipe_id"],
    )


def mark_saved(conn: sqlite3.Connection, job_id: int, recipe_id: int) -> None:
    """Remember which recipe this job's review was saved as."""
    conn.execute("UPDATE extraction_jobs SET saved_recipe_id = ? WHERE id = ?", (recipe_id, job_id))


def _update(conn: sqlite3.Connection, job_id: int, **fields: str | None) -> None:
    fields["updated_at"] = _now()
    assignments = ", ".join(f"{k} = ?" for k in fields)
    # Column names come from this module's own keyword arguments, never user input.
    conn.execute(
        f"UPDATE extraction_jobs SET {assignments} WHERE id = ?",  # noqa: S608
        (*fields.values(), job_id),
    )


def recover_interrupted(conn: sqlite3.Connection) -> None:
    """Jobs left queued/running by a restart will never finish; tell the user."""
    conn.execute(
        """UPDATE extraction_jobs SET status = 'failed', error = ?, updated_at = ?
           WHERE status IN ('queued', 'running')""",
        (RESTARTED_ERROR, _now()),
    )


def prune_old_jobs(conn: sqlite3.Connection, days: int = 7) -> None:
    cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    conn.execute("DELETE FROM extraction_jobs WHERE created_at < ?", (cutoff,))


def _photos_in_use(conn: sqlite3.Connection) -> set[str]:
    """Photo files a recipe shows, or a remaining job's review would show."""
    used = {r[0] for r in conn.execute("SELECT thumbnail_path FROM recipes") if r[0]}
    for (result_json,) in conn.execute(
        "SELECT result_json FROM extraction_jobs WHERE result_json IS NOT NULL"
    ):
        try:
            name = json.loads(result_json).get("thumbnail_path")
        except (ValueError, AttributeError):
            continue
        if isinstance(name, str):
            used.add(name)
    return used


def prune_unused_thumbnails(
    conn: sqlite3.Connection, thumbnails_dir: Path, days: int = 7
) -> list[str]:
    """Delete photos no recipe or job uses, once they're `days` old; return their names.

    Every import downloads its photo, but only saved recipes keep using it. Run after
    prune_old_jobs, so photos of the jobs it removed are no longer in use. The age
    limit leaves alone a photo that a job running right now has just saved. Only files
    named the way the app names photos are ever touched.
    """
    if not thumbnails_dir.is_dir():
        return []
    used = _photos_in_use(conn)
    cutoff = time.time() - days * 24 * 60 * 60
    removed = []
    for path in sorted(thumbnails_dir.iterdir()):
        if path.name in used or safe_thumbnail(path.name) is None or not path.is_file():
            continue
        if path.stat().st_mtime < cutoff:
            path.unlink(missing_ok=True)
            removed.append(path.name)
    if removed:
        log.info("Deleted %d photo(s) from imports that were never saved", len(removed))
    return removed


class StageTimer:
    """Logs how long each step of a job took, and the whole job, so the journal
    shows what's slow (e.g. "Job 7: Reading the caption… took 41.0 s")."""

    def __init__(self, job_id: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.job_id = job_id
        self.clock = clock
        self.started = clock()
        self._stage: str | None = None
        self._stage_started = self.started

    def _end_stage(self, now: float) -> None:
        if self._stage is not None:
            took = now - self._stage_started
            log.info("Job %s: %s took %.1f s", self.job_id, self._stage, took)

    def stage(self, name: str) -> None:
        now = self.clock()
        self._end_stage(now)
        self._stage, self._stage_started = name, now

    def finish(self, outcome: str) -> None:
        now = self.clock()
        self._end_stage(now)
        self._stage = None
        log.info("Job %s %s in %.1f s", self.job_id, outcome, now - self.started)


class JobWorker:
    def __init__(self, db_path: Path, runner: Runner, uploads_dir: Path | None = None) -> None:
        self.db_path = db_path
        self.runner = runner
        # Each job's photos wait in uploads_dir/job-<id>/ until it has run.
        self.uploads_dir = uploads_dir or db_path.parent / "uploads"
        self._queue: queue.Queue[int | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._conn: sqlite3.Connection | None = None

    @property
    def conn(self) -> sqlite3.Connection:
        if self._conn is None:
            self._conn = db.connect(self.db_path)
        return self._conn

    def start(self) -> None:
        if self.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="extraction-worker", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        if self._thread:
            self._queue.put(None)
            self._thread.join(timeout)
        if self._conn is not None and not self.is_alive():
            self._conn.close()
            self._conn = None

    def is_alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def _photo_dir(self, job_id: int) -> Path:
        return self.uploads_dir / f"job-{job_id}"

    def submit(self, conn: sqlite3.Connection, source: str, photos: Sequence[bytes] = ()) -> int:
        check_photos(photos)
        job_id = create_job(conn, source, has_photos=bool(photos))
        if photos:
            folder = self._photo_dir(job_id)
            try:
                folder.mkdir(parents=True, exist_ok=True)
                for n, photo in enumerate(photos, start=1):
                    (folder / f"{n}.jpg").write_bytes(photo)
            except OSError:
                # Never leave a queued job that would run without its photos.
                shutil.rmtree(folder, ignore_errors=True)
                conn.execute("DELETE FROM extraction_jobs WHERE id = ?", (job_id,))
                raise
        self._queue.put(job_id)
        return job_id

    def _photos(self, job_id: int) -> list[Path]:
        folder = self._photo_dir(job_id)
        if not folder.is_dir():
            return []
        # 1.jpg … 4.jpg: sorted by number keeps the order they were chosen in.
        return sorted(folder.glob("*.jpg"), key=lambda p: int(p.stem))

    def _loop(self) -> None:
        while (job_id := self._queue.get()) is not None:
            try:
                self.run_job(job_id)
            except Exception:  # never let one bad job kill the worker
                log.exception("Job %s crashed the worker loop", job_id)

    def run_job(self, job_id: int) -> None:
        try:
            self._run_job(job_id)
        finally:
            # Whatever happened (even a job that vanished, or a locked database), the
            # upload can go: the recipe's picture is a copy, in thumbnails.
            shutil.rmtree(self._photo_dir(job_id), ignore_errors=True)

    def _run_job(self, job_id: int) -> None:
        conn = self.conn
        job = get_job(conn, job_id)
        if job is None:
            return
        _update(conn, job_id, status="running")
        timer = StageTimer(job_id)

        def on_stage(stage: str) -> None:
            timer.stage(stage)
            _update(conn, job_id, stage=stage)

        try:
            draft = self.runner(job.source, on_stage, self._photos(job_id))
        except ExtractionError as e:
            timer.finish("failed")
            _update(conn, job_id, status="failed", error=str(e))
        except Exception:
            timer.finish("failed")
            log.exception("Extraction job %s failed", job_id)
            _update(conn, job_id, status="failed", error=GENERIC_ERROR)
        else:
            timer.finish("done")
            _update(conn, job_id, status="done", result_json=json.dumps(draft.to_dict()))
