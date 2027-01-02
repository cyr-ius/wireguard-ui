"""Local authentication service: user lookup and credential verification."""

import hashlib
import secrets
from functools import cache

from anyio import to_thread
from sqlalchemy.orm import selectinload
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..exceptions import BadRequestError, ForbiddenError, TooManyRequestsError, UnauthorizedError
from ..models import User
from . import rate_limit
from .oidc import AUTH_SOURCE_OIDC, get_effective_oidc_settings
from .passwords import hash_password, verify_password

# Failed logins are counted twice in a window, for unknown usernames too so the
# lock does not tell whether an account exists:
# - per (username, client IP): LOCKOUT_MAX_FAILURES locks that pair only, so one
#   attacker cannot lock the account out for its owner;
# - per username, from every IP: LOCKOUT_USERNAME_MAX_FAILURES, higher, still
#   stops a brute force spread over many addresses.
LOCKOUT_MAX_FAILURES = 5
LOCKOUT_USERNAME_MAX_FAILURES = 50
LOCKOUT_WINDOW_SECONDS = 15 * 60
LOCKOUT_MESSAGE = "Too many failed attempts. Please try again later."


def lockout_key(username: str) -> str:
    """Return the failure counter key of a username, all client IPs together."""
    return f"lockout:{username.strip().lower()}"


def lockout_ip_prefix(username: str) -> str:
    """Return the prefix of the (username, IP) failure counter keys of a username.

    The username is hashed: the key stays short enough to always keep the IP.
    """
    digest = hashlib.sha256(username.strip().lower().encode("utf-8")).hexdigest()[:32]
    return f"lockout-ip:{digest}:"


def lockout_ip_key(username: str, ip: str) -> str:
    """Return the failure counter key of a username tried from the client ``ip``."""
    return f"{lockout_ip_prefix(username)}{rate_limit.client_key(ip)}"


async def clear_lockout(db: AsyncSession, username: str) -> None:
    """Forget every failure counter of ``username`` (global and per IP)."""
    await rate_limit.reset(db, lockout_key(username))
    await rate_limit.reset_prefix(db, lockout_ip_prefix(username))


async def local_login_allowed(db: AsyncSession) -> bool:
    """Return True if local password login is not disabled by OIDC-only mode."""
    settings = await get_effective_oidc_settings(db)
    return not (settings.enabled and settings.oidc_only)


def _failure_counters(username: str, ip: str) -> tuple[tuple[str, int], tuple[str, int]]:
    """Return the (key, limit) failure counters of ``username`` tried from ``ip``."""
    return (
        (lockout_ip_key(username, ip), LOCKOUT_MAX_FAILURES),
        (lockout_key(username), LOCKOUT_USERNAME_MAX_FAILURES),
    )


async def _refuse_when_locked(db: AsyncSession, username: str, ip: str) -> None:
    """Raise 429 when ``username`` has too many failures, from ``ip`` or in total."""
    for key, limit in _failure_counters(username, ip):
        retry_after = await rate_limit.blocked_for(db, key, limit, LOCKOUT_WINDOW_SECONDS)
        if retry_after is not None:
            raise TooManyRequestsError(LOCKOUT_MESSAGE, headers={"Retry-After": str(retry_after)})


async def _count_failure(db: AsyncSession, username: str, ip: str) -> None:
    """Count one wrong password of ``username`` tried from ``ip``."""
    for key, limit in _failure_counters(username, ip):
        await rate_limit.hit(db, key, limit, LOCKOUT_WINDOW_SECONDS)


async def _matches(password: str, hashed: str) -> bool:
    """Check a password in a thread: bcrypt would block every other request."""
    return await to_thread.run_sync(verify_password, password, hashed)


async def authenticate_user(db: AsyncSession, username: str, password: str, ip: str) -> User:
    """Verify credentials and return the User, raising 401/403/429 on failure.

    After LOCKOUT_MAX_FAILURES wrong passwords for a username from the client
    ``ip``, or LOCKOUT_USERNAME_MAX_FAILURES from every IP together, every
    attempt is refused with 429 until the window ends, even with the right password.
    """
    await _refuse_when_locked(db, username, ip)
    try:
        user = await _check_credentials(db, username, password)
    except UnauthorizedError:
        await _count_failure(db, username, ip)
        raise
    # Only the pair is forgotten: the owner's success does not clear the
    # failures other addresses made against the account.
    await rate_limit.reset(db, lockout_ip_key(username, ip))
    if user.active is False:
        raise ForbiddenError("Account is disabled")
    return user


async def _check_credentials(db: AsyncSession, username: str, password: str) -> User:
    """Return the local user whose password matches, or raise UnauthorizedError."""
    result = await db.exec(
        select(User).where(User.username == username).options(selectinload(User.roles))  # type: ignore[arg-type]
    )
    user = result.one_or_none()

    # An unknown username and an OIDC account (no usable local password) get the
    # same error, after the same bcrypt work as a wrong password: neither the
    # answer nor its timing tells whether a local account exists.
    if user is None or user.auth_source == AUTH_SOURCE_OIDC:
        await _matches(password, await to_thread.run_sync(_dummy_hash))
        raise UnauthorizedError(
            "Incorrect username or password", headers={"WWW-Authenticate": "Bearer"}
        )

    if not await _matches(password, str(user.hashed_password)):
        raise UnauthorizedError(
            "Incorrect username or password", headers={"WWW-Authenticate": "Bearer"}
        )
    return user


@cache
def _dummy_hash() -> str:
    """Return a hash of a random password, checked when there is no account to check."""
    return hash_password(secrets.token_urlsafe(32))


async def set_theme(db: AsyncSession, user: User, theme: str) -> None:
    """Remember the color theme chosen by ``user``."""
    user.theme = theme
    db.add(user)
    await db.commit()


async def revoke_sessions(db: AsyncSession, user: User) -> None:
    """Invalidate every session JWT of ``user`` (logout)."""
    user.revoke_sessions()
    db.add(user)
    await db.commit()


async def change_password(db: AsyncSession, user: User, current: str, new: str, ip: str) -> None:
    """Replace the password of a local account and clear a forced change.

    The current password must be right, and the new one must differ from it:
    otherwise a forced change could be skipped by typing the same password.
    A wrong current password counts as a failed login from ``ip``: a stolen session
    does not allow guessing it.
    """
    if user.auth_source != "local":
        raise BadRequestError("Password change is not available for externally managed accounts")
    await _refuse_when_locked(db, user.username, ip)
    if not await _matches(current, str(user.hashed_password)):
        await _count_failure(db, user.username, ip)
        raise BadRequestError("Current password is incorrect")
    if await _matches(new, str(user.hashed_password)):
        raise BadRequestError("The new password must differ from the current one")
    hashed = await to_thread.run_sync(hash_password, new)
    user.sqlmodel_update({"hashed_password": hashed, "must_change_password": False})
    # Sessions opened with the old password (maybe by someone else) end here.
    user.revoke_sessions()
    db.add(user)
    await db.commit()
