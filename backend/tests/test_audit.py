"""Audit log: admin only, sorted, searched and filtered by the API."""

from __future__ import annotations

import pytest

from backend.app.config import app_settings
from backend.app.database import AsyncSessionLocal
from backend.app.services.audit import log_event

from .conftest import ClientFactory, set_password

pytestmark = pytest.mark.anyio


async def test_events_are_sorted_searched_and_filtered(api: ClientFactory) -> None:
    async with AsyncSessionLocal() as db:
        await log_event(db, "client.created", actor="alice", target="client:laptop_1")
        await log_event(db, "auth.login_failed", actor="mallory", success=False)
        await log_event(db, "client.deleted", actor="alice", target="client:phone")
    await set_password(app_settings.admin_username)
    admin = await api(app_settings.admin_username)

    async def actions(**params: str) -> list[str]:
        page = (await admin.get("/api/audit", params=params)).json()
        return [event["action"] for event in page["items"] if event["action"] != "auth.login"]

    assert await actions() == ["client.deleted", "auth.login_failed", "client.created"]
    assert await actions(sort="action", order="asc") == [
        "auth.login_failed",
        "client.created",
        "client.deleted",
    ]
    assert await actions(search="mallory") == ["auth.login_failed"]
    assert await actions(search="laptop_1") == ["client.created"]
    assert await actions(success="false") == ["auth.login_failed"]
    assert await actions(action="client.deleted") == ["client.deleted"]
    assert (await admin.get("/api/audit", params={"sort": "details"})).status_code == 422
