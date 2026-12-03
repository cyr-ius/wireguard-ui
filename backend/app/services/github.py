"""Latest release of the application, read from the GitHub API."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from ..config import GITHUB_REPOSITORY, app_settings
from ..exceptions import NotFoundError, UpstreamError
from .http import FetchError, fetch_json

logger = logging.getLogger(__name__)

LATEST_RELEASE_URL = f"https://api.github.com/repos/{GITHUB_REPOSITORY}/releases/latest"


async def fetch_latest_release(
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Return the latest release document of the repository.

    Raises NotFoundError when UPDATE_CHECK_ENABLED is false (no outbound call),
    and UpstreamError, with a neutral message, when GitHub cannot be read.
    ``transport`` replaces the network in tests.
    """
    if not app_settings.update_check_enabled:
        raise NotFoundError("Update check is disabled")
    try:
        return await fetch_json(
            LATEST_RELEASE_URL,
            headers={"Accept": "application/vnd.github+json"},
            transport=transport,
        )
    except FetchError as exc:
        logger.warning("GitHub latest release lookup failed: %s", exc)
        raise UpstreamError("Unable to reach GitHub API") from exc
