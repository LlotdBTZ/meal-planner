"""Refuse changes (POSTs) sent by other websites: cross-site request forgery (CSRF).

Browsers say where a request came from: ``Sec-Fetch-Site`` (all current browsers) and
``Origin`` (on every POST). A form on another site that posts to this app is refused,
so it can't clear the week or delete a recipe in the user's name. That matters most
when login is off, since there's then no ``SameSite`` session cookie to stop it.

Requests with neither header (curl, scripts, very old browsers) are let through: they
aren't something a website can make a visitor's browser send.
"""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# "none" is the user's own action (a typed address, a bookmark); "same-origin" is this app.
ALLOWED_FETCH_SITES = frozenset({"same-origin", "none"})
MESSAGE = "This change came from another website, so it was blocked."


def is_cross_site(method: str, headers: Mapping[str, str], host: str) -> bool:
    """True if a change request came from another website and must be refused.

    ``headers`` must have lower-case keys; ``host`` is this request's Host header.
    """
    if method.upper() in SAFE_METHODS:
        return False
    site = headers.get("sec-fetch-site")
    if site is not None:
        return site not in ALLOWED_FETCH_SITES
    origin = headers.get("origin")
    if origin is None:
        return False
    # Compare host and port only: a TLS-terminating proxy could change the scheme.
    return urlsplit(origin).netloc.lower() != host.lower()


class CrossSiteMiddleware:
    """Pure ASGI middleware applying :func:`is_cross_site` to every request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            request = Request(scope)
            if is_cross_site(request.method, request.headers, request.headers.get("host", "")):
                response: Response
                if request.url.path.startswith("/api/"):
                    response = JSONResponse({"detail": MESSAGE}, status_code=403)
                else:
                    response = PlainTextResponse(MESSAGE, status_code=403)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
