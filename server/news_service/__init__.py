"""Standalone local news-page response provider for the shared HTTP router."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


NEWS_PATH = "/news"


@dataclass(frozen=True)
class Response:
    status: int
    headers: tuple[tuple[str, str], ...]
    body: bytes


_PAGE = Path(__file__).with_name("index.html").read_bytes()
_NEWS_RESPONSE = Response(
    status=200,
    headers=(
        ("Content-Type", "text/html; charset=utf-8"),
        ("Content-Length", str(len(_PAGE))),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
        (
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'",
        ),
    ),
    body=_PAGE,
)


def route(method: str, target: str) -> Response | None:
    """Return the local page response when the shared router receives GET /news."""
    if method != "GET" or not target.startswith("/") or urlsplit(target).path != NEWS_PATH:
        return None
    return _NEWS_RESPONSE
