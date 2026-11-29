"""First start: the admin account is created without a logged password."""

from __future__ import annotations

import logging

import pytest
from sqlmodel import SQLModel, select

from backend.app.auth import verify_password
from backend.app.config import app_settings
from backend.app.database import AsyncSessionLocal, engine
from backend.app.models import User
from backend.app.services.seed import seed_initial_data

pytestmark = pytest.mark.anyio


async def test_initial_admin_password_is_never_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
        await conn.run_sync(SQLModel.metadata.create_all)

    with caplog.at_level(logging.DEBUG):
        await seed_initial_data()

    async with AsyncSessionLocal() as db:
        admin = (
            await db.exec(
                select(User).where(User.username == app_settings.admin_username)
            )
        ).one()
    assert "reset-password" in caplog.text
    # No word of the logs is the password that was hashed.
    assert not any(
        verify_password(word, admin.hashed_password) for word in caplog.text.split()
    )
