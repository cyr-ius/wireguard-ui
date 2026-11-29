"""Local authentication service: user lookup and credential verification."""

from sqlalchemy.orm import selectinload
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import verify_password
from ..exceptions import ForbiddenError, UnauthorizedError
from ..models import OidcSettings, User
from .oidc import AUTH_SOURCE_OIDC


async def local_login_allowed(db: AsyncSession) -> bool:
    """Return True if local password login is not disabled by OIDC-only mode."""
    settings = (await db.exec(select(OidcSettings))).one_or_none()
    if settings is None:
        return True
    return not (settings.enabled and settings.oidc_only)


async def authenticate_user(db: AsyncSession, username: str, password: str) -> User:
    """Verify credentials and return the User, raising 401/403 on failure."""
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
    if user.active is False:
        raise ForbiddenError("Account is disabled")
    return user
