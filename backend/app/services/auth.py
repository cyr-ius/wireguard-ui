"""Local authentication service: user lookup and credential verification."""

from sqlalchemy.orm import selectinload
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..exceptions import BadRequestError, ForbiddenError, TooManyRequestsError, UnauthorizedError
from ..models import OidcSettings, User
from . import rate_limit
from .oidc import AUTH_SOURCE_OIDC
from .passwords import hash_password, verify_password

# Failed logins allowed per username in a window before the account is locked
# until the window ends. Counted for unknown usernames too, so the lock does not
# tell whether an account exists.
LOCKOUT_MAX_FAILURES = 5
LOCKOUT_WINDOW_SECONDS = 15 * 60
LOCKOUT_MESSAGE = "Too many failed attempts. Please try again later."


def lockout_key(username: str) -> str:
    """Return the failure counter key of a username."""
    return f"lockout:{username.strip().lower()}"


async def local_login_allowed(db: AsyncSession) -> bool:
    """Return True if local password login is not disabled by OIDC-only mode."""
    settings = (await db.exec(select(OidcSettings))).one_or_none()
    if settings is None:
        return True
    return not (settings.enabled and settings.oidc_only)


async def authenticate_user(db: AsyncSession, username: str, password: str) -> User:
    """Verify credentials and return the User, raising 401/403/429 on failure.

    After LOCKOUT_MAX_FAILURES wrong passwords for a username, every attempt is
    refused with 429 until the window ends, even with the right password.
    """
    key = lockout_key(username)
    retry_after = await rate_limit.blocked_for(
        db, key, LOCKOUT_MAX_FAILURES, LOCKOUT_WINDOW_SECONDS
    )
    if retry_after is not None:
        raise TooManyRequestsError(LOCKOUT_MESSAGE, headers={"Retry-After": str(retry_after)})
    try:
        user = await _check_credentials(db, username, password)
    except UnauthorizedError:
        await rate_limit.hit(db, key, LOCKOUT_MAX_FAILURES, LOCKOUT_WINDOW_SECONDS)
        raise
    await rate_limit.reset(db, key)
    if user.active is False:
        raise ForbiddenError("Account is disabled")
    return user


async def _check_credentials(db: AsyncSession, username: str, password: str) -> User:
    """Return the local user whose password matches, or raise UnauthorizedError."""
    result = await db.exec(
        select(User).where(User.username == username).options(selectinload(User.roles))  # type: ignore[arg-type]
    )
    user = result.one_or_none()

    # OIDC-provisioned accounts have no usable local password and must only
    # authenticate through the OIDC flow; reject them with the same generic
    # error to avoid disclosing the account's auth source.
    if user is not None and user.auth_source == AUTH_SOURCE_OIDC:
        raise UnauthorizedError(
            "Incorrect username or password", headers={"WWW-Authenticate": "Bearer"}
        )

    if not user or not verify_password(password, str(user.hashed_password)):
        raise UnauthorizedError(
            "Incorrect username or password", headers={"WWW-Authenticate": "Bearer"}
        )
    return user


async def change_password(db: AsyncSession, user: User, current: str, new: str) -> None:
    """Replace the password of a local account and clear a forced change.

    The current password must be right, and the new one must differ from it:
    otherwise a forced change could be skipped by typing the same password.
    """
    if user.auth_source != "local":
        raise BadRequestError("Password change is not available for externally managed accounts")
    if not verify_password(current, str(user.hashed_password)):
        raise BadRequestError("Current password is incorrect")
    if verify_password(new, str(user.hashed_password)):
        raise BadRequestError("The new password must differ from the current one")
    user.sqlmodel_update({"hashed_password": hash_password(new), "must_change_password": False})
    db.add(user)
    await db.commit()
