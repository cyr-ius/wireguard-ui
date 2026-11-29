"""OIDC settings and authentication router."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import create_access_token, get_current_admin, set_auth_cookies
from ..database import get_db
from ..exceptions import AppError
from ..models import User
from ..proxy import client_ip, is_https
from ..schemas import (
    OidcAuthorizeResponse,
    OidcCallbackRequest,
    OidcPublicConfig,
    OidcSettingsResponse,
    OidcSettingsUpdate,
    TokenResponse,
    UserResponse,
)
from ..services.audit import log_event
from ..services.oidc import (
    OIDC_DEFAULT,
    OIDC_FLOW_COOKIE,
    OIDC_FLOW_TTL,
    exchange_code,
    fetch_discovery_document,
    get_or_create_oidc_settings,
    read_flow,
    start_authorization,
    to_oidc_response,
)

# The flow cookie is only ever needed by the callback.
_FLOW_COOKIE_PATH = "/api/oidc"

router = APIRouter()


@router.get("/settings", response_model=OidcSettingsResponse)
async def get_oidc_settings(
    _: Annotated[User, Depends(get_current_admin)], db: Annotated[AsyncSession, Depends(get_db)]
):
    """Return the current OIDC settings."""
    return to_oidc_response(await get_or_create_oidc_settings(db))


@router.put("/settings", response_model=OidcSettingsResponse)
async def update_oidc_settings(
    payload: OidcSettingsUpdate,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Update OIDC settings, validating OIDC-only mode requirements."""
    if payload.oidc_only and not payload.enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OIDC-only mode requires OIDC authentication to be enabled.",
        )

    settings = await get_or_create_oidc_settings(db)
    settings.sqlmodel_update(
        {
            "enabled": payload.enabled,
            "oidc_only": payload.oidc_only,
            "issuer": payload.issuer or "",
            "client_id": payload.client_id or "",
            "client_secret": payload.client_secret or "",
            "redirect_uri": payload.redirect_uri or "",
            "post_logout_redirect_uri": payload.post_logout_redirect_uri or "",
            "response_type": payload.response_type,
            "scope": payload.scope,
        }
    )
    db.add(settings)
    await db.commit()
    await db.refresh(settings)
    await log_event(db, "oidc_settings.updated", actor=current_admin, ip_address=client_ip(request))
    return to_oidc_response(settings)


@router.get("/config", response_model=OidcPublicConfig)
async def get_oidc_public_config(
    db: Annotated[AsyncSession, Depends(get_db)],
) -> OidcPublicConfig:
    """Return public OIDC config including authorization and logout endpoints."""
    settings = await get_or_create_oidc_settings(db)

    authorization_endpoint = ""
    end_session_endpoint = ""

    if settings.enabled and settings.issuer:
        try:
            discovery = await fetch_discovery_document(settings.issuer)
            authorization_endpoint = str(discovery.get("authorization_endpoint", ""))
            end_session_endpoint = str(discovery.get("end_session_endpoint", ""))
        except AppError:
            pass

    return OidcPublicConfig(
        enabled=settings.enabled,
        oidc_only=settings.oidc_only,
        issuer=settings.issuer,
        client_id=settings.client_id,
        redirect_uri=settings.redirect_uri,
        post_logout_redirect_uri=settings.post_logout_redirect_uri,
        response_type=settings.response_type,
        scope=settings.scope,
        authorization_endpoint=authorization_endpoint,
        end_session_endpoint=end_session_endpoint,
    )


@router.post("/authorize", response_model=OidcAuthorizeResponse)
async def oidc_authorize(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> OidcAuthorizeResponse:
    """Start a login: return the IdP authorization URL (state, nonce, PKCE S256).

    The matching state, nonce and code_verifier are kept in a signed HttpOnly
    cookie scoped to /api/oidc, checked and cleared by the callback.
    """
    authorization_url, flow_token = await start_authorization(db)
    response.set_cookie(
        OIDC_FLOW_COOKIE,
        flow_token,
        max_age=int(OIDC_FLOW_TTL.total_seconds()),
        httponly=True,
        secure=is_https(request),
        samesite="lax",
        path=_FLOW_COOKIE_PATH,
    )
    return OidcAuthorizeResponse(authorization_url=authorization_url)


@router.post("/callback", response_model=TokenResponse)
async def oidc_callback(
    body: OidcCallbackRequest,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Exchange an OIDC authorization code for an application JWT and session cookie.

    Requires the state issued by /authorize to this browser (flow cookie). The
    cookie is cleared on success and otherwise expires after OIDC_FLOW_TTL; the
    IdP's authorization code is single-use anyway.
    """
    flow = read_flow(request.cookies.get(OIDC_FLOW_COOKIE), body.state)
    response.delete_cookie(
        OIDC_FLOW_COOKIE,
        path=_FLOW_COOKIE_PATH,
        httponly=True,
        secure=is_https(request),
        samesite="lax",
    )
    user = await exchange_code(db, body.code, flow)
    token = create_access_token({"sub": user.username})
    set_auth_cookies(response, request, token)
    await log_event(db, "auth.login", actor=user, details="oidc", ip_address=client_ip(request))
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


@router.delete("/reset", status_code=status.HTTP_204_NO_CONTENT)
async def reset_oidc_settings(
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Reset OIDC settings to their defaults."""
    settings = await get_or_create_oidc_settings(db)
    settings.sqlmodel_update(OIDC_DEFAULT)
    db.add(settings)
    await db.commit()
    await db.refresh(settings)
    await log_event(db, "oidc_settings.reset", actor=current_admin, ip_address=client_ip(request))
