"""Administration command line of WireGuard UI.

Run from the directory that holds ``backend/`` (``/app`` in the container, where
the ``wireguard-ui-cli`` wrapper does it)::

    python -m backend.app.cli reset-password admin

Commands: ``migrate``, ``create-admin``, ``reset-password``, ``revoke-tokens``.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path

from alembic.config import Config
from email_validator import EmailNotValidError, validate_email
from sqlmodel import or_, select

from alembic import command

from .database import AsyncSessionLocal, engine
from .models import PersonalAccessToken, Role, User
from .services.audit import log_event
from .services.auth import clear_lockout
from .services.passwords import generate_password, hash_password
from .services.pat import delete_tokens

EXIT_OK = 0
EXIT_ERROR = 1

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"


def migrate() -> int:
    """Upgrade the database schema to the latest Alembic revision."""
    command.upgrade(Config(str(ALEMBIC_INI)), "head")
    sys.stdout.write("Database schema is up to date\n")
    return EXIT_OK


async def create_admin(username: str, email: str) -> int:
    """Create a local administrator with a random password printed on stdout.

    The password goes to stdout only, never to a log, and must be changed at the
    first login. An existing username or email is refused.
    """
    try:
        email = validate_email(email, check_deliverability=False).normalized
    except EmailNotValidError as exc:
        sys.stderr.write(f"error: invalid email: {exc}\n")
        return EXIT_ERROR
    if not 3 <= len(username) <= 255 or any(ord(c) < 32 for c in username):
        sys.stderr.write("error: the username must be 3 to 255 printable characters\n")
        return EXIT_ERROR
    async with AsyncSessionLocal() as db:
        taken = await db.exec(
            select(User).where(or_(User.username == username, User.email == email))
        )
        if taken.first() is not None:
            sys.stderr.write("error: this username or email is already in use\n")
            return EXIT_ERROR
        admin_role = (await db.exec(select(Role).where(Role.name == "admin"))).one()
        password = generate_password()
        user = User.model_validate(
            {
                "username": username,
                "email": email,
                "hashed_password": hash_password(password),
                "auth_source": "local",
                "active": True,
                "must_change_password": True,
            }
        )
        user.roles = [admin_role]
        db.add(user)
        await db.commit()
        await log_event(db, "user.created", actor="cli", target=f"user:{username}")

    sys.stdout.write(f"Administrator {username!r} created, password: {password}\n")
    return EXIT_OK


async def revoke_tokens(username: str) -> int:
    """Delete every Personal Access Token of ``username`` and print how many."""
    async with AsyncSessionLocal() as db:
        user = (await db.exec(select(User).where(User.username == username))).one_or_none()
        if user is None:
            sys.stderr.write(f"error: no user named {username!r}\n")
            return EXIT_ERROR
        tokens = (
            await db.exec(select(PersonalAccessToken).where(PersonalAccessToken.user_id == user.id))
        ).all()
        await delete_tokens(db, user.id)
        await db.commit()
        for token in tokens:
            await log_event(db, "pat.revoked", actor="cli", target=f"pat:{token.name}")

    sys.stdout.write(f"{len(tokens)} token(s) of {username!r} revoked\n")
    return EXIT_OK


async def reset_password(username: str) -> int:
    """Give a local account a new random password and print it on stdout.

    Its sessions and Personal Access Tokens are revoked.
    The password goes to stdout only, never to a log. Accounts managed by an
    identity provider (OIDC) are refused: they have no local password.
    """
    async with AsyncSessionLocal() as db:
        user = (await db.exec(select(User).where(User.username == username))).one_or_none()
        if user is None:
            sys.stderr.write(f"error: no user named {username!r}\n")
            return EXIT_ERROR
        if user.auth_source != "local":
            sys.stderr.write(
                f"error: {username!r} is managed by an identity provider (OIDC) "
                "and has no local password\n"
            )
            return EXIT_ERROR

        password = generate_password()
        user.hashed_password = hash_password(password)
        user.revoke_sessions()
        await delete_tokens(db, user.id)
        # Printed on a terminal: the user must replace it at their next login.
        user.must_change_password = True
        db.add(user)
        await db.commit()
        # The reset is the way out of a lockout: the new password works at once.
        await clear_lockout(db, username)
        await log_event(db, "auth.password_reset", actor="cli", target=f"user:{username}")

    sys.stdout.write(f"New password of {username!r}: {password}\n")
    return EXIT_OK


def _build_parser() -> argparse.ArgumentParser:
    """Return the parser of the command line."""
    parser = argparse.ArgumentParser(
        prog="wireguard-ui-cli", description="WireGuard UI administration."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="upgrade the database schema to the latest revision")
    admin = commands.add_parser(
        "create-admin",
        help="create a local administrator with a random password and print it",
    )
    admin.add_argument("username", help="name of the account")
    admin.add_argument("--email", required=True, help="email address of the account")
    reset = commands.add_parser(
        "reset-password",
        help="give a local account a new random password and print it",
    )
    reset.add_argument("username", help="name of the account")
    revoke = commands.add_parser(
        "revoke-tokens", help="revoke every Personal Access Token of a user"
    )
    revoke.add_argument("username", help="name of the account")
    return parser


async def _run(args: argparse.Namespace) -> int:
    """Run the selected command, then release the database connections."""
    try:
        if args.command == "create-admin":
            return await create_admin(args.username, args.email)
        if args.command == "revoke-tokens":
            return await revoke_tokens(args.username)
        return await reset_password(args.username)
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    """Parse ``argv`` and run the command; return the exit code."""
    args = _build_parser().parse_args(argv)
    if args.command == "migrate":
        # Alembic drives its own (synchronous) engine, outside the event loop.
        return migrate()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    sys.exit(main())
