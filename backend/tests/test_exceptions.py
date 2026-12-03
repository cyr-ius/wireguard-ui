"""Error responses: neither a failed command nor an unexpected error reaches the client as-is."""

from __future__ import annotations

import httpx
import pytest

from backend.app.config import app_settings
from backend.app.main import app
from backend.app.routers import server
from backend.app.services.wireguard import WireGuardError

from .conftest import ClientFactory, set_password

pytestmark = pytest.mark.anyio

SYSTEM_DETAIL = "wg: Unable to access interface wg0: /etc/wireguard/wg0.conf"


async def test_wireguard_error_is_logged_not_returned(
    api: ClientFactory, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def failing_keypair() -> dict[str, str]:
        raise WireGuardError(SYSTEM_DETAIL)

    monkeypatch.setattr(server, "generate_keypair", failing_keypair)
    await set_password(app_settings.admin_username)
    admin = await api(app_settings.admin_username)

    response = await admin.post("/api/server/keypair")

    assert response.status_code == 500
    assert response.json()["code"] == "WIREGUARD_ERROR"
    assert SYSTEM_DETAIL not in response.text
    assert SYSTEM_DETAIL in caplog.text


async def test_unexpected_error_returns_a_generic_message(
    api: ClientFactory, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def broken_keypair() -> dict[str, str]:
        raise RuntimeError(SYSTEM_DETAIL)

    monkeypatch.setattr(server, "generate_keypair", broken_keypair)
    await set_password(app_settings.admin_username)
    admin = await api(app_settings.admin_username)
    # The server re-raises the error after the handler answered: keep the response.
    admin._transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)

    response = await admin.post("/api/server/keypair")

    assert response.status_code == 500
    assert response.json()["code"] == "INTERNAL_SERVER_ERROR"
    assert SYSTEM_DETAIL not in response.text
    assert SYSTEM_DETAIL in caplog.text
