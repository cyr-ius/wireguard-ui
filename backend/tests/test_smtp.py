"""SMTP routes: a configuration error is reported as such, not as a server error."""

from __future__ import annotations

import pytest
from sqlmodel import select

from backend.app.config import app_settings
from backend.app.database import AsyncSessionLocal
from backend.app.models import SmtpSettings

from .conftest import ClientFactory, set_password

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
