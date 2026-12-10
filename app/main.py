"""FastAPI application entry point."""

from __future__ import annotations

import logging
import socket
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from app import db, jobs
from app.auth import Auth, LoginRequired, login_redirect
from app.auth import router as auth_router
from app.config import Settings, get_settings, key_warnings
from app.csrf import CrossSiteMiddleware
from app.limits import BodyLimitMiddleware
from app.routes import api, pages
from app.templating import STATIC_DIR

if TYPE_CHECKING:  # the real pipeline imports yt-dlp; load it only when a job runs
    from app.extraction.pipeline import Pipeline
    from app.extraction.schema import RecipeDraft

logger = logging.getLogger(__name__)


class RevalidatedStaticFiles(StaticFiles):
    """Static files a browser must check with the server (ETag, then a cheap 304)
    before reusing. Without this Safari guessed its own expiry and kept an old
    release's style.css for days."""

    def file_response(self, *args: Any, **kwargs: Any) -> Response:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def _installed_version() -> str:
    """The version this release was installed with (pyproject.toml), or "unknown".

    The Pi pip-installs every release, so this names the release that's running
    (including after a rollback). It's "unknown" only when run from an
    uninstalled checkout.
    """
    try:
        return metadata.version("meal-planner")
    except metadata.PackageNotFoundError:
        return "unknown"


def _pipeline_runner(settings: Settings) -> jobs.Runner:
    """Build the real pipeline lazily, on the worker thread, at the first job."""
    pipeline: Pipeline | None = None

    def run(source: str, on_stage: Callable[[str], None], photos: Sequence[Path]) -> RecipeDraft:
        nonlocal pipeline
        if pipeline is None:
            from app.extraction.pipeline import build_pipeline

            pipeline = build_pipeline(settings)
        return pipeline.run(source, on_stage, photos)

    return run


def create_app(settings: Settings | None = None, runner: jobs.Runner | None = None) -> FastAPI:
    settings = settings or get_settings()
    for warning in key_warnings(settings):
        logger.warning(warning)

    conn = db.connect(settings.db_path)
    db.migrate(conn)
    jobs.recover_interrupted(conn)
    jobs.prune_old_jobs(conn)
    jobs.prune_unused_thumbnails(conn, settings.thumbnails_dir)
    conn.close()
    uploads_dir = settings.work_dir / "uploads"
    jobs.clear_uploads(uploads_dir)  # their jobs were just marked failed

    worker = jobs.JobWorker(settings.db_path, runner or _pipeline_runner(settings), uploads_dir)
    worker.start()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        worker.stop()

    app = FastAPI(
        title="Meal Planner", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    app.state.settings = settings
    app.state.auth = Auth(settings)
    app.state.jobs = worker
    app.add_middleware(CrossSiteMiddleware)
    app.add_middleware(BodyLimitMiddleware)  # outermost: refuse before anything reads it

    @app.exception_handler(LoginRequired)
    def _login_required(request: Request, exc: LoginRequired) -> Response:
        return login_redirect(exc)

    version = _installed_version()

    @app.get("/health")
    def health() -> dict[str, str]:
        # No login needed (deploy checks use it). The version lets anyone on the
        # LAN/tailnet confirm which release is running.
        return {"status": "ok", "version": version}

    app.mount("/static", RevalidatedStaticFiles(directory=STATIC_DIR), name="static")
    app.include_router(auth_router)
    app.include_router(api.router)
    app.include_router(pages.router)
    return app


# Listens on the LAN on purpose (phones connect to it); the Pi's firewall limits who can.
LISTEN_HOST = "0.0.0.0"  # noqa: S104


def port_problem(host: str, port: int) -> str | None:
    """A plain-English reason the app may not listen on `port`, or None.

    Only a refused permission is explained: uvicorn would log a bare "[Errno 13]" and
    systemd would restart it every few seconds. Other bind errors (port in use) are left
    to uvicorn, whose message already says what's wrong.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((host, port))
    except PermissionError:
        return (
            f"Meal Planner isn't allowed to use port {port}. Ports below 1024 need the "
            "service file from v0.20.0 or later: on the Pi, re-run deploy/install.sh "
            "(README, 'A simple address'), or set PORT=8080 in the .env file."
        )
    except OSError:
        return None
    return None


def configure_logging() -> None:
    """Send the app's own info lines (e.g. each job step's time) to stderr, which
    systemd puts in the journal. Without a handler, Python only prints warnings."""
    app_logger = logging.getLogger("app")
    app_logger.setLevel(logging.INFO)
    if not app_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        app_logger.addHandler(handler)


def run() -> None:
    import uvicorn

    configure_logging()
    settings = get_settings()
    if problem := port_problem(LISTEN_HOST, settings.port):
        raise SystemExit(problem)  # printed to stderr (the journal), exit status 1
    uvicorn.run(create_app(settings), host=LISTEN_HOST, port=settings.port, workers=1)


if __name__ == "__main__":
    run()
