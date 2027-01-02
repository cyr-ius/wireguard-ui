"""OIDC provider errors: the cause is logged, the client gets a neutral message."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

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


async def test_the_discovery_document_is_fetched_once_for_everyone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    down = True

    async def provider(url: str, **_: object) -> dict:
        calls.append(url)
        await asyncio.sleep(0)
        if down:
            raise UpstreamError("down")
        return {"issuer": "https://idp.example.test"}

    monkeypatch.setattr(oidc, "fetch_json", provider)
    fetch = oidc.fetch_discovery_document

    failures = await asyncio.gather(
        *(fetch("https://idp.example.test") for _ in range(3)), return_exceptions=True
    )
    assert [type(f) for f in failures] == [UpstreamError] * 3 and len(calls) == 1

    down = False
    monkeypatch.setattr(oidc, "METADATA_FAILURE_TTL_SECONDS", 0)
    oidc.clear_metadata()
    documents = await asyncio.gather(*(fetch("https://idp.example.test") for _ in range(3)))
    assert documents == [{"issuer": "https://idp.example.test"}] * 3 and len(calls) == 2


async def test_rotated_signing_keys_are_fetched_again(monkeypatch: pytest.MonkeyPatch) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    kids = iter(["old", "new"])

    async def provider(url: str, **_: object) -> dict:
        return {"keys": [{**jwk, "kid": next(kids), "use": "sig", "alg": "RS256"}]}

    monkeypatch.setattr(oidc, "fetch_json", provider)
    settings = OidcSettings(issuer="https://idp.example.test", client_id="wireguard-ui")
    discovery = {"jwks_uri": "https://idp.example.test/jwks"}
    claims = {
        "iss": "https://idp.example.test",
        "aud": "wireguard-ui",
        "sub": "subject-1",
        "nonce": "nonce",
        "exp": datetime.now(UTC) + timedelta(minutes=5),
    }
    token = jwt.encode(claims, key, algorithm="RS256", headers={"kid": "new"})

    verified = await oidc.verify_id_token(discovery, settings, token, "nonce")

    assert verified["sub"] == "subject-1"
