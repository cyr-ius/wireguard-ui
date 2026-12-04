"""Audit log: admin only, sorted, searched and filtered by the API."""

from __future__ import annotations

import json
import socket
from collections.abc import Iterator

import pytest

from backend.app.config import app_settings
from backend.app.database import AsyncSessionLocal
from backend.app.services import audit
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


@pytest.fixture
def syslog_server(monkeypatch: pytest.MonkeyPatch) -> Iterator[socket.socket]:
    """A UDP syslog server on localhost, set as AUDIT_SYSLOG_HOST."""
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))
    server.settimeout(5)
    monkeypatch.setattr(app_settings, "audit_syslog_host", "127.0.0.1")
    monkeypatch.setattr(app_settings, "audit_syslog_port", server.getsockname()[1])
    audit._syslog_logger.cache_clear()
    yield server
    audit._syslog_logger.cache_clear()
    server.close()


async def test_events_are_copied_to_syslog_as_one_json_line(
    syslog_server: socket.socket,
) -> None:
    async with AsyncSessionLocal() as db:
        await log_event(db, "auth.login_failed", actor="mallory", target="x\nforged", success=False)

    message = syslog_server.recv(4096).decode().rstrip("\x00")

    # <36> = facility auth (4) * 8 + severity warning (4): a failure.
    assert message.startswith("<36>wireguard-ui: ")
    event = json.loads(message.split(": ", 1)[1])
    assert (event["action"], event["actor"], event["success"]) == (
        "auth.login_failed",
        "mallory",
        False,
    )
    assert "\n" not in message  # a line break in a field cannot forge a syslog line
