"""FastAPI application entry point."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from importlib import metadata
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from app import db, jobs
from app.auth import Auth, LoginRequired, login_redirect
from app.auth import router as auth_router
from app.config import Settings, get_settings
from app.csrf import CrossSiteMiddleware
from app.routes import api, pages
from app.templating import STATIC_DIR

if TYPE_CHECKING:  # the real pipeline imports yt-dlp; load it only when a job runs
    from app.extraction.pipeline import Pipeline
    from app.extraction.schema import RecipeDraft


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

    def run(source: str, on_stage: Callable[[str], None]) -> RecipeDraft:
        nonlocal pipeline
        if pipeline is None:
            from app.extraction.pipeline import build_pipeline

            pipeline = build_pipeline(settings)
        return pipeline.run(source, on_stage)

    return run


def create_app(settings: Settings | None = None, runner: jobs.Runner | None = None) -> FastAPI:
    settings = settings or get_settings()

    conn = db.connect(settings.db_path)
    db.migrate(conn)
    jobs.recover_interrupted(conn)
    jobs.prune_old_jobs(conn)
    jobs.prune_unused_thumbnails(conn, settings.thumbnails_dir)
    conn.close()

    worker = jobs.JobWorker(settings.db_path, runner or _pipeline_runner(settings))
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


def run() -> None:
    import uvicorn

    settings = get_settings()
    # Listens on the LAN on purpose (phones connect to it); the Pi's firewall limits who can.
    uvicorn.run(create_app(settings), host="0.0.0.0", port=settings.port, workers=1)  # noqa: S104


if __name__ == "__main__":
    run()
