"""WireGuard server settings: the private key goes in, it never comes out."""

from __future__ import annotations

import base64

import pytest
from sqlmodel import select

from backend.app.config import app_settings
from backend.app.database import AsyncSessionLocal
from backend.app.models import WireGuardServer
from backend.app.routers import server as server_router

from .conftest import ClientFactory, set_password

pytestmark = pytest.mark.anyio

PRIVATE, PUBLIC, OTHER = (base64.b64encode(bytes([n]) * 32).decode() for n in range(3))
SERVER = {"address": "10.0.0.1/24", "listen_port": 51820, "public_key": PUBLIC}


async def test_a_blank_private_key_keeps_the_saved_one(
    api: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def skip() -> None:
        """Write no file."""

    monkeypatch.setattr(server_router, "write_server_config", skip)
    await set_password(app_settings.admin_username)
    admin = await api(app_settings.admin_username)

    async def put(**values: object) -> int:
        return (await admin.put("/api/server", json=SERVER | values)).status_code

    assert await put() == 422  # nothing saved yet to keep
    assert await put(private_key=PRIVATE) == 200
    assert await put(private_key="", listen_port=51821) == 200
    assert await put(public_key=OTHER) == 422  # would not match the saved private key

    response = await admin.get("/api/server")
    assert response.json()["private_key_set"] is True
    assert response.json()["listen_port"] == 51821
    assert PRIVATE not in response.text
    async with AsyncSessionLocal() as db:
        assert (await db.exec(select(WireGuardServer.private_key))).one() == PRIVATE
