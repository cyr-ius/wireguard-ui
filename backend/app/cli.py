"""Administration command line of WireGuard UI.

Run from the directory that holds ``backend/`` (``/app`` in the container, where
the ``wireguard-ui-cli`` wrapper does it)::

    python -m backend.app.cli reset-password admin
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence

from sqlmodel import select

from .database import AsyncSessionLocal, engine
from .models import User
from .services import rate_limit
from .services.audit import log_event
from .services.auth import lockout_key
from .services.passwords import generate_password, hash_password

EXIT_OK = 0
EXIT_ERROR = 1


async def reset_password(username: str) -> int:
    """Give a local account a new random password and print it on stdout.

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
        # Printed on a terminal: the user must replace it at their next login.
        user.must_change_password = True
        db.add(user)
        await db.commit()
        # The reset is the way out of a lockout: the new password works at once.
        await rate_limit.reset(db, lockout_key(username))
        await log_event(db, "auth.password_reset", actor="cli", target=f"user:{username}")

    sys.stdout.write(f"New password of {username!r}: {password}\n")
    return EXIT_OK


def _build_parser() -> argparse.ArgumentParser:
    """Return the parser of the command line."""
    parser = argparse.ArgumentParser(
        prog="wireguard-ui-cli", description="WireGuard UI administration."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    reset = commands.add_parser(
        "reset-password",
        help="give a local account a new random password and print it",
    )
    reset.add_argument("username", help="name of the account")
    return parser


async def _run(args: argparse.Namespace) -> int:
    """Run the selected command, then release the database connections."""
    try:
        return await reset_password(args.username)
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> int:
    """Parse ``argv`` and run the command; return the exit code."""
    args = _build_parser().parse_args(argv)
    return asyncio.run(_run(args))


if __name__ == "__main__":
    sys.exit(main())
