"""OIDC: secret never returned, environment wins, id_token always verified."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlmodel import select

from backend.app.config import app_settings
from backend.app.database import AsyncSessionLocal
from backend.app.exceptions import AppError, UnauthorizedError, UpstreamError
from backend.app.models import OidcSettings, User
from backend.app.services import oidc

from .conftest import ClientFactory, set_password

pytestmark = pytest.mark.anyio

SECRET = "oidc-client-secret-value"
SETTINGS = {
    "enabled": False,
    "issuer": "https://ui.example.test",
    "client_id": "wireguard-ui",
    "client_secret": SECRET,
    "redirect_uri": "https://wg.example.test/auth/callback",
}


async def _admin(api: ClientFactory):
    await set_password(app_settings.admin_username)
    return await api(app_settings.admin_username)


async def _saved() -> OidcSettings:
    async with AsyncSessionLocal() as db:
        return (await db.exec(select(OidcSettings))).one()


async def test_the_client_secret_is_never_returned_and_blank_keeps_it(
    api: ClientFactory,
) -> None:
    admin = await _admin(api)

    saved = await admin.put("/api/oidc/settings", json=SETTINGS)
    kept = await admin.put("/api/oidc/settings", json={**SETTINGS, "client_secret": ""})
    read = await admin.get("/api/oidc/settings")

    for response in (saved, kept, read):
        assert response.status_code == 200
        assert SECRET not in response.text
        assert response.json()["client_secret_set"] is True
    assert (await _saved()).client_secret == SECRET


async def test_a_variable_wins_over_the_ui_and_locks_the_field(
    api: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_settings, "oidc_issuer", "https://env.example.test")
    admin = await _admin(api)

    response = await admin.put("/api/oidc/settings", json=SETTINGS)

    assert response.json()["issuer"] == "https://env.example.test"
    assert response.json()["locked"] == {"issuer": "OIDC_ISSUER"}
    # The submitted value of a locked field is ignored, the variable is not saved.
    assert (await _saved()).issuer == ""


async def test_a_concurrent_first_login_returns_the_account_created_meanwhile(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    claims = {"sub": "subject-1", "preferred_username": "dana", "email": "dana@example.test"}
    async with AsyncSessionLocal() as db:
        first = await oidc.find_or_create_user(db, claims, "https://idp.example.test")
    real_lookup = oidc.get_user_by_oidc_identity
    lookups = 0

    async def lookup_missing_once(*args: object) -> User | None:
        # The first lookup runs before the other request commits its account.
        nonlocal lookups
        lookups += 1
        return None if lookups == 1 else await real_lookup(*args)

    monkeypatch.setattr(oidc, "get_user_by_oidc_identity", lookup_missing_once)
    monkeypatch.setattr(oidc, "account_conflict", _no_conflict)
    async with AsyncSessionLocal() as db:
        second = await oidc.find_or_create_user(db, claims, "https://idp.example.test")

    assert second.id == first.id


async def _no_conflict(*args: object) -> bool:
    return False


@pytest.mark.parametrize(
    ("id_token_claims", "userinfo_sub", "refused"),
    [
        ({}, "subject-1", None),
        ({"nonce": "other"}, "subject-1", UnauthorizedError),
        ({}, "subject-2", UnauthorizedError),
        (None, "subject-1", UpstreamError),
    ],
    ids=["valid", "wrong nonce", "userinfo of another subject", "no id_token"],
)
async def test_the_id_token_is_verified_even_with_a_userinfo_endpoint(
    monkeypatch: pytest.MonkeyPatch,
    id_token_claims: dict[str, str] | None,
    userinfo_sub: str,
    refused: type[AppError] | None,
) -> None:
    idp = "https://idp.example.test"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    tokens = {"access_token": "access"}
    if id_token_claims is not None:
        claims = {
            "iss": idp,
            "aud": "wireguard-ui",
            "sub": "subject-1",
            "nonce": "expected",
            "exp": datetime.now(UTC) + timedelta(minutes=5),
            **id_token_claims,
        }
        tokens["id_token"] = jwt.encode(claims, key, algorithm="RS256", headers={"kid": "k"})
    answers: dict[str, dict[str, Any]] = {
        f"{idp}/.well-known/openid-configuration": {
            "issuer": idp,
            "token_endpoint": f"{idp}/token",
            "userinfo_endpoint": f"{idp}/userinfo",
            "jwks_uri": f"{idp}/jwks",
        },
        f"{idp}/token": tokens,
        f"{idp}/jwks": {"keys": [{**jwk, "kid": "k", "use": "sig", "alg": "RS256"}]},
        f"{idp}/userinfo": {"sub": userinfo_sub, "preferred_username": "dana"},
    }

    async def provider(url: str, **_: object) -> dict[str, Any]:
        return answers[url]

    monkeypatch.setattr(oidc, "fetch_json", provider)
    flow = {"nonce": "expected", "code_verifier": "verifier"}
    async with AsyncSessionLocal() as db:
        settings = await oidc.get_or_create_oidc_settings(db)
        settings.sqlmodel_update({**SETTINGS, "enabled": True, "issuer": idp})
        db.add(settings)
        await db.commit()

        if refused is None:
            user = await oidc.exchange_code(db, "code", flow)
            assert (user.username, user.oidc_subject) == ("dana", "subject-1")
        else:
            with pytest.raises(refused):
                await oidc.exchange_code(db, "code", flow)
