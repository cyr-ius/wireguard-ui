"""Outbound HTTP requests that return JSON: timeout and bounded response size."""

from __future__ import annotations

import json
from typing import Any

import httpx

# The JSON documents fetched here (discovery, JWKS, tokens, a release) are a few
# kilobytes; anything far larger is not one of them.
MAX_RESPONSE_BYTES = 1024 * 1024
TIMEOUT_SECONDS = 10
# Length of the upstream error body kept in a FetchError, for the server logs.
_DETAIL_CHARS = 200


class FetchError(Exception):
    """An outbound request failed. Its message is for the server logs, not a client."""


async def fetch_json(
    url: str,
    *,
    method: str = "GET",
    data: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    max_bytes: int = MAX_RESPONSE_BYTES,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Send the request and return the JSON object of the response.

    The body is read up to ``max_bytes``. Raises FetchError when the server is
    unreachable, answers an error status, or sends something too large or that is
    not a JSON object. ``transport`` replaces the network in tests.
    """
    body = bytearray()
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=transport) as client:
            async with client.stream(method, url, data=data, headers=headers or {}) as response:
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > max_bytes:
                        raise FetchError(f"response larger than {max_bytes} bytes")
                if response.is_error:
                    detail = body[:_DETAIL_CHARS].decode("utf-8", "replace").strip()
                    raise FetchError(f"HTTP {response.status_code}: {detail!r}")
        parsed = json.loads(body)
    except httpx.HTTPError as exc:
        raise FetchError(f"{type(exc).__name__}: {exc}") from exc
    except ValueError as exc:
        raise FetchError("response is not JSON") from exc
    if not isinstance(parsed, dict):
        raise FetchError("response is not a JSON object")
    return parsed
