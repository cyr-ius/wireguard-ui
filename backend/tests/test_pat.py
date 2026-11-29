"""Personal access tokens: a user only lists and revokes their own tokens."""

from __future__ import annotations

import pytest

from .conftest import ClientFactory, create_user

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
