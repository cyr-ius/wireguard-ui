"""SMTP routes: a configuration error is reported as such, not as a server error."""

from __future__ import annotations

import pytest
from pydantic import SecretStr
from sqlmodel import select

from backend.app.config import app_settings
from backend.app.database import AsyncSessionLocal
from backend.app.models import SmtpSettings

from .conftest import ClientFactory, create_user, set_password

pytestmark = pytest.mark.anyio


async def test_invalid_sender_is_a_400_not_a_500(api: ClientFactory) -> None:
    async with AsyncSessionLocal() as db:
        smtp = (await db.exec(select(SmtpSettings))).one()
        smtp.sqlmodel_update(
            {
                "server": "smtp.example.com",
                "port": 587,
                "from_address": "not-an-email",
                "username": None,
            }
        )
        db.add(smtp)
        await db.commit()
    await set_password(app_settings.admin_username)
    admin = await api(app_settings.admin_username)

    response = await admin.post("/api/smtp/test", json={"recipient": "someone@example.com"})

    assert response.status_code == 400


async def test_variables_win_over_the_ui_and_the_password_stays_out(
    api: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_settings, "smtp_host", "smtp.env.example.test")
    monkeypatch.setattr(app_settings, "smtp_password", SecretStr("smtp-env-password"))
    monkeypatch.setattr(app_settings, "smtp_security", "tls")
    await set_password(app_settings.admin_username)
    admin = await api(app_settings.admin_username)

    response = await admin.put(
        "/api/smtp", json={"smtp_server": "smtp.ui.example.test", "smtp_port": 25, "smtp_tls": True}
    )

    body = response.json()
    assert (body["smtp_server"], body["smtp_port"]) == ("smtp.env.example.test", 25)
    assert (body["smtp_tls"], body["smtp_ssl"], body["smtp_password_set"]) == (False, True, True)
    assert body["locked"] == {
        "smtp_server": "SMTP_HOST",
        "smtp_password": "SMTP_PASSWORD",
        "smtp_tls": "SMTP_SECURITY",
        "smtp_ssl": "SMTP_SECURITY",
    }
    assert "smtp-env-password" not in response.text
    async with AsyncSessionLocal() as db:
        smtp = (await db.exec(select(SmtpSettings))).one()
    # The variables are never written to the database.
    assert (smtp.server, smtp.password) == (None, None)


async def test_reset_restores_the_defaults_and_is_audited(api: ClientFactory) -> None:
    async with AsyncSessionLocal() as db:
        smtp = (await db.exec(select(SmtpSettings))).one()
        smtp.sqlmodel_update({"server": "smtp.example.com", "port": 587})
        db.add(smtp)
        await db.commit()
    await set_password(app_settings.admin_username)
    admin = await api(app_settings.admin_username)

    response = await admin.delete("/api/smtp/reset")

    assert response.status_code == 200
    assert response.json()["smtp_server"] is None
    events = (await admin.get("/api/audit", params={"action": "smtp_settings.reset"})).json()
    assert events["total"] == 1


async def test_reset_requires_the_admin_role(api: ClientFactory) -> None:
    await create_user("bob")

    assert (await (await api()).delete("/api/smtp/reset")).status_code == 401
    assert (await (await api("bob")).delete("/api/smtp/reset")).status_code == 403


async def test_update_rejects_values_longer_than_the_columns(api: ClientFactory) -> None:
    await set_password(app_settings.admin_username)
    admin = await api(app_settings.admin_username)

    response = await admin.put("/api/smtp", json={"smtp_server": "a" * 256})

    assert response.status_code == 422
