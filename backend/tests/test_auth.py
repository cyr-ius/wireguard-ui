"""Authentication routes: changing one's password follows the password policy."""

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
