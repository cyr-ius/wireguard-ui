"""
JWT authentication helpers and FastAPI dependency functions.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBearer,
    OAuth2PasswordBearer,
)
from sqlalchemy.orm import selectinload
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from .config import app_settings
from .database import get_db
from .models import User
from .proxy import is_https
from .services.pat import TOKEN_PREFIX, resolve_user_from_pat

SECRET_KEY = app_settings.signing_key()
ALGORITHM = app_settings.jwt_algorithm
EXPIRE_MIN = app_settings.access_token_expire_minutes

# Names of the cookies / header used for the browser session and CSRF protection.
ACCESS_COOKIE = "access_token"
CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"

# JWT claim holding the user's session secret (User.fs_uniquifier).
SESSION_CLAIM = "sid"

# Cookie security is fixed, not configurable: "lax" blocks cross-site unsafe
# requests while keeping top-level navigation working, and the CSRF middleware
# covers the residual cases. "Secure" is derived from the (proxy-aware) scheme.
COOKIE_SAMESITE: Literal["lax"] = "lax"

# auto_error=False so the Bearer header stays optional: the browser SPA
# authenticates via the HttpOnly cookie, while API clients may still use Bearer.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/token", auto_error=False)

# Second scheme purely so Swagger's Authorize dialog also offers a plain
# "paste a Bearer token" option — needed to authorize with a Personal Access
# Token, which has no username/password to feed the OAuth2 password flow.
bearer_scheme = HTTPBearer(auto_error=False, description="JWT or Personal Access Token")


def _cookie_secure(request: Request) -> bool:
    """Set the ``Secure`` flag only when the request is actually over HTTPS.

    Honours ``X-Forwarded-Proto`` from a trusted proxy so the cookie is marked
    secure in production, while staying usable on plain-HTTP local dev.
    """
    return is_https(request)


def set_auth_cookies(response: Response, request: Request, token: str) -> None:
    """Set the HttpOnly session cookie and a JS-readable CSRF cookie."""
    secure = _cookie_secure(request)
    max_age = EXPIRE_MIN * 60
    response.set_cookie(
        ACCESS_COOKIE,
        token,
        max_age=max_age,
        httponly=True,
        secure=secure,
        samesite=COOKIE_SAMESITE,
        path="/",
    )
    response.set_cookie(
        CSRF_COOKIE,
        secrets.token_urlsafe(32),
        max_age=max_age,
        httponly=False,
        secure=secure,
        samesite=COOKIE_SAMESITE,
        path="/",
    )


def clear_auth_cookies(response: Response, request: Request) -> None:
    """Remove the session and CSRF cookies (used on logout)."""
    secure = _cookie_secure(request)
    response.delete_cookie(
        ACCESS_COOKIE, path="/", httponly=True, secure=secure, samesite=COOKIE_SAMESITE
    )
    response.delete_cookie(
        CSRF_COOKIE, path="/", httponly=False, secure=secure, samesite=COOKIE_SAMESITE
    )


def create_access_token(user: User, expires_delta: timedelta | None = None) -> str:
    """Create and return a signed session JWT for ``user``.

    The ``sid`` claim carries the user's session secret (``fs_uniquifier``):
    rotating it with :meth:`User.revoke_sessions` (logout, password change)
    invalidates every session JWT issued before, without waiting for ``exp``.
    """
    payload = {
        "sub": user.username,
        SESSION_CLAIM: user.fs_uniquifier,
        "exp": datetime.now(UTC) + (expires_delta or timedelta(minutes=EXPIRE_MIN)),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


async def get_token(
    request: Request,
    bearer: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    oauth_bearer: Annotated[str | None, Depends(oauth2_scheme)],
) -> str:
    """Return the session JWT or PAT, from the cookie or either Bearer scheme."""
    token = (
        request.cookies.get(ACCESS_COOKIE)
        or (bearer.credentials if bearer else None)
        or oauth_bearer
    )
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return token


async def require_session(token: Annotated[str, Depends(get_token)]) -> None:
    """Refuse (403) a request authenticated by a Personal Access Token.

    For the creation of tokens: a stolen token must not renew itself.
    """
    if token.startswith(TOKEN_PREFIX):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A Personal Access Token cannot create another one: sign in instead.",
        )


# Routes a user whose password must be changed may still call.
PASSWORD_CHANGE_ALLOWED_PATHS = frozenset(
    {"/api/auth/me", "/api/auth/me/theme", "/api/auth/config", "/api/auth/change-password"}
)


async def get_current_user(
    request: Request,
    token: Annotated[str, Depends(get_token)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """Return the authenticated user; 403 while their password must be changed."""
    user = await _resolve_user(token, db)
    if user.must_change_password and request.url.path not in (PASSWORD_CHANGE_ALLOWED_PATHS):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Password change required",
        )
    return user


async def _resolve_user(token: str, db: AsyncSession) -> User:
    """Resolve the authenticated User from a JWT session or a PAT, raise 401 if invalid."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if token.startswith(TOKEN_PREFIX):
        user = await resolve_user_from_pat(db, token)
        if user is None:
            raise credentials_exception
        return user

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str | None = payload.get("sub")
        if not username:
            raise credentials_exception
    except jwt.InvalidTokenError:
        raise credentials_exception from None

    result = await db.exec(
        select(User).where(User.username == username).options(selectinload(User.roles))  # type: ignore
    )
    user = result.one_or_none()
    if user is None or user.active is False:
        raise credentials_exception
    # A session revoked since the token was issued (logout, password change).
    session_id = payload.get(SESSION_CLAIM)
    if not isinstance(session_id, str) or not secrets.compare_digest(
        session_id, user.fs_uniquifier
    ):
        raise credentials_exception
    return user


async def get_current_user_optional(request: Request, db: AsyncSession) -> User | None:
    """Best-effort resolve the current user from the session cookie; None if absent/invalid.

    For endpoints (like logout) that must succeed even when the session has
    already expired, but still want to attribute an audit event when possible.
    """
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        return None
    try:
        return await _resolve_user(token, db)
    except HTTPException:
        return None


async def get_current_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Raise 403 unless the current user has the 'admin' role."""
    if not current_user.has_role("admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return current_user
