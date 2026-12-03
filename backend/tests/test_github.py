"""Latest release from GitHub: bounded, and every failure is a neutral 502."""

from __future__ import annotations

import httpx
import pytest

from backend.app.config import app_settings
from backend.app.exceptions import NotFoundError, UpstreamError
from backend.app.services.github import fetch_latest_release
from backend.app.services.http import MAX_RESPONSE_BYTES

from .conftest import ClientFactory

pytestmark = pytest.mark.anyio

RELEASE = {
    "html_url": "https://example.test/r",
    "name": "1.0",
    "tag_name": "1.0",
    "published_at": "x",
}


def _transport(response: httpx.Response) -> httpx.MockTransport:
    return httpx.MockTransport(lambda request: response)


async def test_the_release_document_is_returned() -> None:
    assert await fetch_latest_release(_transport(httpx.Response(200, json=RELEASE))) == RELEASE


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, text="internal detail of GitHub"),
        httpx.Response(200, text="not json"),
        httpx.Response(200, json=["not", "an", "object"]),
        httpx.Response(200, content=b"x" * (MAX_RESPONSE_BYTES + 1)),
    ],
    ids=["error status", "not json", "not an object", "too large"],
)
async def test_a_bad_answer_is_a_neutral_upstream_error(response: httpx.Response) -> None:
    with pytest.raises(UpstreamError) as raised:
        await fetch_latest_release(_transport(response))

    assert raised.value.detail == "Unable to reach GitHub API"


async def test_an_unreachable_github_is_an_upstream_error() -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(UpstreamError):
        await fetch_latest_release(httpx.MockTransport(fail))


async def test_a_disabled_update_check_makes_no_call(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_settings, "update_check_enabled", False)

    def fail(request: httpx.Request) -> httpx.Response:
        raise AssertionError("GitHub must not be called")

    with pytest.raises(NotFoundError):
        await fetch_latest_release(httpx.MockTransport(fail))


async def test_the_route_requires_authentication(api: ClientFactory) -> None:
    assert (await (await api()).get("/api/status/latest-release")).status_code == 401
