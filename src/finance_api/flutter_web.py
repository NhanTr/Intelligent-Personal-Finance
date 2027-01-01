"""Serve Flutter assets after API routes without swallowing unknown API requests."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.routing import Match, Mount
from starlette.types import Scope


class _FlutterMount(Mount):
    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        # A catch-all StaticFiles mount would return 405 even for nonexistent POST routes.
        if scope["type"] != "http" or scope["method"] not in {"GET", "HEAD"}:
            return Match.NONE, {}
        return super().matches(scope)


def mount_flutter(app: FastAPI, directory: str | Path) -> None:
    files = StaticFiles(directory=directory, html=True)
    app.router.routes.append(_FlutterMount("/", app=files, name="flutter-web"))
