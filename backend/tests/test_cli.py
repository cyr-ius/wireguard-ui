"""Administration CLI: ``reset-password`` sets a password printed on stdout only."""

from __future__ import annotations

import pytest
from sqlalchemy.orm import selectinload
from sqlmodel import select

from backend.app import cli
from backend.app.config import app_settings
from backend.app.database import AsyncSessionLocal
from backend.app.models import AuditLog, PersonalAccessToken, RateLimitCounter, User
from backend.app.services import pat as pat_service
from backend.app.services import rate_limit
from backend.app.services.auth import LOCKOUT_MAX_FAILURES, lockout_ip_key, lockout_key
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
            await rate_limit.hit(
                db, lockout_ip_key(username, "192.0.2.1"), LOCKOUT_MAX_FAILURES, 900
            )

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


async def test_create_admin_prints_a_password_to_change_at_first_login(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert await cli.create_admin("root2", "root2@example.com") == cli.EXIT_OK
    assert await cli.create_admin("root2", "other@example.com") == cli.EXIT_ERROR

    password = capsys.readouterr().out.strip().rsplit(" ", 1)[-1]
    async with AsyncSessionLocal() as db:
        user = (
            await db.exec(
                select(User).where(User.username == "root2").options(selectinload(User.roles))
            )
        ).one()
    assert verify_password(password, user.hashed_password)
    assert [role.name for role in user.roles] == ["admin"]
    assert user.must_change_password is True


async def test_revoke_tokens_deletes_every_token_of_the_user(
    capsys: pytest.CaptureFixture[str],
) -> None:
    alice = await create_user("alice")
    bob = await create_user("bob")
    async with AsyncSessionLocal() as db:
        for owner, name in [(alice, "ci"), (alice, "laptop"), (bob, "bob-ci")]:
            await pat_service.create_token(db, owner.id, name, "30d")

    assert await cli.revoke_tokens("alice") == cli.EXIT_OK
    assert await cli.revoke_tokens("nobody") == cli.EXIT_ERROR

    assert "2 token(s)" in capsys.readouterr().out
    async with AsyncSessionLocal() as db:
        left = (await db.exec(select(PersonalAccessToken.name))).all()
    assert left == ["bob-ci"]


def test_migrate_upgrades_to_the_latest_revision(monkeypatch: pytest.MonkeyPatch) -> None:
    upgrades: list[tuple[str, str]] = []
    monkeypatch.setattr(
        cli.command, "upgrade", lambda config, rev: upgrades.append((config.config_file_name, rev))
    )

    assert cli.main(["migrate"]) == cli.EXIT_OK
    assert upgrades == [(str(cli.ALEMBIC_INI), "head")]
