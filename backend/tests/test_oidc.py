"""OIDC settings: the client secret is never returned, the environment wins."""

from __future__ import annotations

import pytest
from sqlmodel import select

from backend.app.config import app_settings
from backend.app.database import AsyncSessionLocal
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
