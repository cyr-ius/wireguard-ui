"""OIDC provider errors: the cause is logged, the client gets a neutral message."""

from __future__ import annotations

import logging

import httpx
import pytest

from backend.app.exceptions import UpstreamError
from backend.app.services import http, oidc

pytestmark = pytest.mark.anyio

PROVIDER_DETAIL = "internal-host.corp:8443 refused client wgui"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(400, json={"error": "invalid_grant", "detail": PROVIDER_DETAIL}),
        httpx.Response(200, text=PROVIDER_DETAIL),
    ],
    ids=["error status", "not json"],
)
async def test_the_provider_detail_is_logged_not_returned(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, response: httpx.Response
) -> None:
    real_fetch = http.fetch_json

    async def fetch_through_mock(url: str, **kwargs: object) -> dict:
        return await real_fetch(url, transport=httpx.MockTransport(lambda _: response), **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(http, "fetch_json", fetch_through_mock)

    with caplog.at_level(logging.WARNING), pytest.raises(UpstreamError) as raised:
        await oidc.fetch_json("https://idp.example.test/token", method="POST")

    assert PROVIDER_DETAIL not in raised.value.detail
    assert raised.value.detail == "OIDC provider request failed. Check the server logs."
    if response.status_code == 400:
        assert PROVIDER_DETAIL in caplog.text


async def test_a_network_error_does_not_reveal_the_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(PROVIDER_DETAIL, request=request)

    real_fetch = http.fetch_json

    async def fetch_through_mock(url: str, **kwargs: object) -> dict:
        return await real_fetch(url, transport=httpx.MockTransport(refuse), **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(http, "fetch_json", fetch_through_mock)

    with pytest.raises(UpstreamError) as raised:
        await oidc.fetch_json("https://idp.example.test/.well-known/openid-configuration")

    assert PROVIDER_DETAIL not in raised.value.detail
