"""OIDC provider errors: the cause is logged, the client gets a neutral message."""

from __future__ import annotations

import logging

import httpx
import pytest

from backend.app.exceptions import UnauthorizedError, UpstreamError
from backend.app.models import OidcSettings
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


async def test_an_invalid_id_token_does_not_reveal_why(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def empty_jwks(url: str, **kwargs: object) -> dict:
        return {"keys": []}

    monkeypatch.setattr(oidc, "fetch_json", empty_jwks)
    settings = OidcSettings(issuer="https://idp.example.test", client_id="wireguard-ui")
    discovery = {"jwks_uri": "https://idp.example.test/jwks"}

    with caplog.at_level(logging.WARNING), pytest.raises(UnauthorizedError) as raised:
        await oidc.verify_id_token(discovery, settings, "not-a-jwt", "nonce")

    assert raised.value.detail == "OIDC id_token verification failed."
    assert "id_token verification failed" in caplog.text  # the reason is logged
