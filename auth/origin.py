"""Reject cross-site requests that would reuse a signed-in browser's cookies."""

from __future__ import annotations

from urllib.parse import urlsplit

from fastapi import HTTPException, Request


def check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    expected = urlsplit(str(request.base_url))
    if request.headers.get("sec-fetch-site") == "cross-site" or (
        origin and urlsplit(origin)[:2] != expected[:2]
    ):
        raise HTTPException(403, "Cross-origin settings requests are not allowed.")
