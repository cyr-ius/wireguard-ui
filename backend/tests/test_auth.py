"""Authentication routes: password policy and forced password change."""

from __future__ import annotations

import pytest

from .conftest import PASSWORD, ClientFactory, create_user

pytestmark = pytest.mark.anyio


async def test_change_password_enforces_the_policy(api: ClientFactory) -> None:
    await create_user("erin")
    client = await api("erin")

    weak = await client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "weak-secret"},
    )
    strong = await client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "Another-strong-pw-2"},
    )

    assert weak.status_code == 422
    assert "weak-secret" not in weak.text  # a refused password is never echoed
    assert strong.status_code == 204


async def test_forced_password_change_blocks_the_api_until_done(
    api: ClientFactory,
) -> None:
    await create_user("frank", must_change_password=True)
    client = await api("frank")
    change = "/api/auth/change-password"

    assert (await client.get("/api/auth/me")).json()["must_change_password"] is True
    assert (await client.get("/api/pat")).status_code == 403
    # Typing the current password again does not lift the obligation.
    same = await client.post(
        change, json={"current_password": PASSWORD, "new_password": PASSWORD}
    )
    assert same.status_code == 400

    new = {"current_password": PASSWORD, "new_password": "Brand-new-pass-3"}
    assert (await client.post(change, json=new)).status_code == 204
    assert (await client.get("/api/pat")).status_code == 200
    assert (await client.get("/api/auth/me")).json()["must_change_password"] is False
