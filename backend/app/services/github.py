"""Latest release of the application, read from the GitHub API."""

from __future__ import annotations

import json
from typing import Any

import httpx

from ..config import GITHUB_REPOSITORY
from ..exceptions import UpstreamError

LATEST_RELEASE_URL = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest"
# A release document is a few kilobytes; anything far larger is not one.
MAX_RESPONSE_BYTES = 1024 * 1024
_TIMEOUT_SECONDS = 10
_UNREACHABLE = "Unable to reach GitHub API"


async def fetch_latest_release(
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Return the latest release document of the repository.

    The response is read up to MAX_RESPONSE_BYTES. Raises UpstreamError when GitHub
    is unreachable, answers an error, or sends something that is not a JSON object.
    ``transport`` replaces the network in tests.
    """
    body = bytearray()
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS, transport=transport) as client:
            async with client.stream(
                "GET", LATEST_RELEASE_URL, headers={"Accept": "application/vnd.github+json"}
            ) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_RESPONSE_BYTES:
                        raise UpstreamError(_UNREACHABLE)
        release = json.loads(body)
    except (httpx.HTTPError, ValueError) as exc:
        raise UpstreamError(_UNREACHABLE) from exc
    if not isinstance(release, dict):
        raise UpstreamError(_UNREACHABLE)
    return release
