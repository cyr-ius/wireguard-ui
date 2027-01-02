"""Authentication router: login, current user, password change."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import (
    clear_auth_cookies,
    create_access_token,
    get_current_user,
    get_current_user_optional,
    set_auth_cookies,
)
from ..config import app_settings
from ..database import get_db
from ..exceptions import AppError
from ..models import User
from ..proxy import client_ip
from ..schemas import (
    AppConfigResponse,
    LoginRequest,
    PasswordChangeRequest,
    ThemeUpdate,
    TokenResponse,
    UserResponse,
)
from ..services import auth as auth_service
from ..services.audit import log_event
from ..services.auth import authenticate_user, local_login_allowed

router = APIRouter()


@router.post("/token", response_model=TokenResponse)
async def login_for_access_token(
    request: Request,
    response: Response,
    credentials: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """OAuth2 password-flow token endpoint used by the Swagger UI."""
    if not await local_login_allowed(db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local authentication is disabled. Use OIDC sign-in instead.",
        )
    try:
        user = await authenticate_user(
            db, credentials.username, credentials.password, client_ip(request)
        )
    except AppError:
        await log_event(
            db,
            "auth.login_failed",
            actor=credentials.username,
            ip_address=client_ip(request),
            success=False,
        )
        raise
    token = create_access_token(user)
    set_auth_cookies(response, request, token)
    await log_event(db, "auth.login", actor=user, ip_address=client_ip(request))
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


@router.post("/login", response_model=TokenResponse)
async def login(
    credentials: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Authenticate and return a JWT access token, setting the session cookie."""
    if not await local_login_allowed(db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Local authentication is disabled. Use OIDC sign-in instead.",
        )
    try:
        user = await authenticate_user(
            db, credentials.username, credentials.password, client_ip(request)
        )
    except AppError:
        await log_event(
            db,
            "auth.login_failed",
            actor=credentials.username,
            ip_address=client_ip(request),
            success=False,
        )
        raise
    token = create_access_token(user)
    set_auth_cookies(response, request, token)
    await log_event(db, "auth.login", actor=user, ip_address=client_ip(request))
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Clear the session and CSRF cookies, regardless of whether they were still valid.

    The session JWTs of the user are revoked too: a copy of the cookie stops
    working at once instead of at its expiry.
    """
    clear_auth_cookies(response, request)
    user = await get_current_user_optional(request, db)
    if user is not None:
        await auth_service.revoke_sessions(db, user)
        await log_event(db, "auth.logout", actor=user, ip_address=client_ip(request))


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: Annotated[User, Depends(get_current_user)]):
    """Return the authenticated user's profile."""
    return UserResponse.model_validate(current_user)


@router.put("/me/theme", status_code=status.HTTP_204_NO_CONTENT)
async def set_my_theme(
    body: ThemeUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Remember the color theme of the current user, on every device."""
    await auth_service.set_theme(db, current_user, body.theme)


@router.get("/config", response_model=AppConfigResponse)
async def get_app_config(_: Annotated[User, Depends(get_current_user)]):
    """Return client-facing feature flags (e.g. whether PATs are enabled)."""
    return AppConfigResponse(api_keys_enabled=app_settings.api_keys_enabled)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(
    body: PasswordChangeRequest,
    request: Request,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Change the current user's password after verifying the old one.

    Every other session of the user is revoked; this one gets a new session JWT.
    """
    await auth_service.change_password(
        db, current_user, body.current_password, body.new_password, client_ip(request)
    )
    set_auth_cookies(response, request, create_access_token(current_user))
    await log_event(db, "auth.password_changed", actor=current_user, ip_address=client_ip(request))
