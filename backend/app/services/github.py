"""Latest release of the application, read from the GitHub API."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from ..config import GITHUB_REPOSITORY
from ..exceptions import UpstreamError
from .http import FetchError, fetch_json

logger = logging.getLogger(__name__)

LATEST_RELEASE_URL = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest"


async def fetch_latest_release(
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Return the latest release document of the repository.

    Raises UpstreamError, with a neutral message, when GitHub cannot be read.
    ``transport`` replaces the network in tests.
    """
    try:
        return await fetch_json(
            LATEST_RELEASE_URL,
            headers={"Accept": "application/vnd.github+json"},
            transport=transport,
        )
    except FetchError as exc:
        logger.warning("GitHub latest release lookup failed: %s", exc)
        raise UpstreamError("Unable to reach GitHub API") from exc
