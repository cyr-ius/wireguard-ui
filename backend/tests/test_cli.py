"""Administration CLI: ``reset-password`` sets a password printed on stdout only."""

from __future__ import annotations

import pytest
from sqlmodel import select

from backend.app import cli
from backend.app.config import app_settings
from backend.app.database import AsyncSessionLocal
from backend.app.models import AuditLog, RateLimitCounter, User
from backend.app.services import rate_limit
from backend.app.services.auth import LOCKOUT_MAX_FAILURES, lockout_key
from backend.app.services.passwords import password_policy_errors, verify_password

from .conftest import create_user

pytestmark = pytest.mark.anyio


async def test_reset_password_prints_a_working_password(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    username = app_settings.admin_username
    async with AsyncSessionLocal() as db:
        for _ in range(LOCKOUT_MAX_FAILURES):
            await rate_limit.hit(db, lockout_key(username), LOCKOUT_MAX_FAILURES, 900)

    assert await cli.reset_password(username) == cli.EXIT_OK

    password = capsys.readouterr().out.strip().rsplit(" ", 1)[-1]
    assert password_policy_errors(password) == []
    assert password not in caplog.text
    async with AsyncSessionLocal() as db:
        user = (await db.exec(select(User).where(User.username == username))).one()
        assert verify_password(password, user.hashed_password)
        assert user.must_change_password is True
        events = (await db.exec(select(AuditLog))).all()
        assert [(e.action, e.actor_username) for e in events] == [("auth.password_reset", "cli")]
        # The reset lifts a lockout: the new password works at once.
        assert (await db.exec(select(RateLimitCounter))).all() == []


@pytest.mark.parametrize("auth_source", [None, "oidc"])
async def test_reset_password_refuses_unknown_and_oidc_accounts(
    capsys: pytest.CaptureFixture[str], auth_source: str | None
) -> None:
    if auth_source is not None:
        await create_user("alice", auth_source=auth_source)

    assert await cli.reset_password("alice") == cli.EXIT_ERROR

    output = capsys.readouterr()
    assert output.out == ""
    assert output.err.startswith("error:")
