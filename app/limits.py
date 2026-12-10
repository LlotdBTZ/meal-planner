"""Refuse request bodies too big for the Pi before they're read.

Starlette saves every uploaded file to a temporary file while it parses a form, before
a route can look at it, and uvicorn sets no size limit. So without this, one huge
upload (to any POST, not just Add's photos) could fill the Pi's SD card before being
refused. The size is checked from ``Content-Length``, which browsers always send for a
form or ``fetch`` body; uvicorn rejects a body longer than it says. A body with no
length (chunked) is refused, since nothing in the app sends one; a request with neither
header has no body, and is let through.
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from app import jobs

# Add's job: up to 4 photos at their cap, the text (up to 4 bytes a character in
# UTF-8), and room for the multipart headers.
JOBS_PATH = "/api/jobs"
MAX_JOB_BYTES = jobs.MAX_PHOTOS * jobs.MAX_PHOTO_BYTES + 4 * jobs.MAX_SOURCE_CHARS + 64 * 1024
# Every other form is text: a recipe with 100 ingredients is a few tens of KB.
MAX_FORM_BYTES = 1024 * 1024

TOO_BIG = "That's too much to send at once. Try fewer or smaller photos."
TOO_BIG_FORM = "That's too much to send at once."
NO_LENGTH = "The app couldn't tell how much was being sent. Try again."
_BODY_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def body_problem(
    method: str, path: str, content_length: str | None, chunked: bool = False
) -> tuple[int, str] | None:
    """(status, message) if this request's body must be refused, else None."""
    if method.upper() not in _BODY_METHODS:
        return None
    if content_length is None:
        return (411, NO_LENGTH) if chunked else None
    try:
        size = int(content_length)
    except ValueError:
        return 400, NO_LENGTH
    if path == JOBS_PATH:
        return (413, TOO_BIG) if size > MAX_JOB_BYTES else None
    return (413, TOO_BIG_FORM) if size > MAX_FORM_BYTES else None


class BodyLimitMiddleware:
    """Pure ASGI middleware applying :func:`body_problem` to every request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            request = Request(scope)
            problem = body_problem(
                request.method,
                request.url.path,
                request.headers.get("content-length"),
                chunked="transfer-encoding" in request.headers,
            )
            if problem is not None:
                status, message = problem
                response: Response
                if request.url.path.startswith("/api/"):
                    response = JSONResponse({"detail": message}, status_code=status)
                else:
                    response = PlainTextResponse(message, status_code=status)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
