"""Serving a built web page beside the API, from a directory given when the server starts.

The page is mounted at ``/`` after every route, so the API's routes, FastAPI's ``/docs`` and
``/openapi.json``, and the health checks always answer first. A mount at ``/`` fully matches every
path, which would turn a wrong method on an API route into the page's 404 instead of the route's 405,
so the mount never matches ``/api`` or a path under it.

Each response from the page carries a content security policy that keeps the page to its own origin,
and ``index.html`` is sent with ``Cache-Control: no-cache`` so that a new build is picked up. The
API's own responses are left as they are.
"""

from pathlib import Path

from starlette.responses import Response
from starlette.routing import Match, Mount
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from rfc_qa.api.command import INDEX_FILE, check_page_dir

__all__ = ["CONTENT_SECURITY_POLICY", "PageFiles", "PageMount", "check_page_dir", "page_mount"]

# Scripts, styles, fonts and connections only from the page's own origin, images also as data URLs
# (a build can inline a small one), no plugins, no <base> and no framing by another site.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'"
)


class PageFiles(StaticFiles):
    """The built page's files, each response with the page's security headers.

    Paths that resolve outside the directory, including through a symbolic link, are refused by
    ``StaticFiles`` itself, as ``follow_symlink`` is left off."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
        served = scope["path"]
        if served.endswith("/") or served.rsplit("/", 1)[-1] == INDEX_FILE:
            # Every other file of a build has a hashed name, so its validators are enough.
            response.headers["Cache-Control"] = "no-cache"
        return response


class PageMount(Mount):
    """A mount at ``/`` that leaves ``/api`` and every path under it to the API's routes, so that
    a route's 405 and the API's own 404 body are never replaced by the page's 404."""

    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        path: str = scope.get("path", "")
        if path == "/api" or path.startswith("/api/"):
            return Match.NONE, {}
        return super().matches(scope)


def page_mount(directory: Path) -> PageMount:
    """The mount that serves the built page in ``directory`` at ``/``."""
    return PageMount("/", app=PageFiles(directory=directory, html=True), name="page")
