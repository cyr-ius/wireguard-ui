"""Personal access tokens: own tokens only, and none once refused or orphaned."""

from __future__ import annotations

import pytest
from sqlmodel import select

from backend.app.config import app_settings
from backend.app.database import AsyncSessionLocal
from backend.app.models import PersonalAccessToken

from .conftest import ClientFactory, create_user, set_password

pytestmark = pytest.mark.anyio


async def test_a_user_cannot_revoke_the_token_of_another(api: ClientFactory) -> None:
    await create_user("owner")
    await create_user("intruder")
    owner, intruder = await api("owner"), await api("intruder")
    created = await owner.post("/api/pat", json={"name": "ci", "duration": "30d"})
    token_id = created.json()["pat"]["id"]

    assert (await intruder.get("/api/pat")).json() == []
    assert (await intruder.delete(f"/api/pat/{token_id}")).status_code == 404
    assert (await owner.delete(f"/api/pat/{token_id}")).status_code == 204


async def test_a_deleted_user_leaves_no_token_for_the_next_account(api: ClientFactory) -> None:
    await set_password(app_settings.admin_username)
    admin = await api(app_settings.admin_username)
    leaver = await create_user("leaver")
    created = await (await api("leaver")).post(
        "/api/pat", json={"name": "ci", "duration": "unlimited"}
    )
    bearer = {"Authorization": f"Bearer {created.json()['token']}"}

    assert (await admin.delete(f"/api/users/{leaver.id}")).status_code == 204
    newcomer = await create_user("newcomer", role="admin")

    assert newcomer.id == leaver.id  # SQLite reuses the id of the deleted user
    assert (await (await api()).get("/api/users", headers=bearer)).status_code == 401


async def test_disabling_tokens_refuses_those_already_issued(
    api: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    await create_user("owner")
    created = await (await api("owner")).post("/api/pat", json={"name": "ci", "duration": "30d"})
    bearer = {"Authorization": f"Bearer {created.json()['token']}"}
    client = await api()

    assert (await client.get("/api/auth/me", headers=bearer)).status_code == 200
    monkeypatch.setattr(app_settings, "api_keys_enabled", False)
    assert (await client.get("/api/auth/me", headers=bearer)).status_code == 401


async def test_a_token_cannot_create_another_token(api: ClientFactory) -> None:
    await create_user("owner")
    created = await (await api("owner")).post("/api/pat", json={"name": "ci", "duration": "7d"})
    bearer = {"Authorization": f"Bearer {created.json()['token']}"}

    renewed = await (await api()).post(
        "/api/pat", json={"name": "forever", "duration": "unlimited"}, headers=bearer
    )

    assert created.status_code == 201
    assert renewed.status_code == 403


async def test_a_password_reset_revokes_the_tokens(api: ClientFactory) -> None:
    await set_password(app_settings.admin_username)
    admin = await api(app_settings.admin_username)
    owner = await create_user("owner")
    created = await (await api("owner")).post("/api/pat", json={"name": "ci", "duration": "7d"})
    bearer = {"Authorization": f"Bearer {created.json()['token']}"}

    reset = await admin.patch(f"/api/users/{owner.id}", json={"password": "Another-strong-pw-2"})

    assert reset.status_code == 200, reset.text
    async with AsyncSessionLocal() as db:
        assert (await db.exec(select(PersonalAccessToken))).all() == []
    assert (await (await api()).get("/api/auth/me", headers=bearer)).status_code == 401
