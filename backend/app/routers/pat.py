"""Personal Access Token management — each user manages their own tokens."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import get_current_user, require_session
from ..config import app_settings
from ..database import get_db
from ..models import User
from ..proxy import client_ip
from ..schemas import PatCreate, PatCreateResponse, PatResponse
from ..services import pat as pat_service
from ..services.audit import log_event

router = APIRouter()


def _require_api_keys_enabled() -> None:
    if not app_settings.api_keys_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Personal Access Tokens are disabled on this instance.",
        )


@router.get("", response_model=list[PatResponse])
async def list_tokens(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """List the current user's Personal Access Tokens (never the token value)."""
    _require_api_keys_enabled()
    return await pat_service.list_tokens(db, current_user.id)


@router.post(
    "",
    response_model=PatCreateResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_session)],
)
async def create_token(
    data: PatCreate,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Issue a new Personal Access Token. The raw token is only ever returned here."""
    _require_api_keys_enabled()

    raw_token, pat = await pat_service.create_token(db, current_user.id, data.name, data.duration)

    await log_event(
        db,
        "pat.created",
        actor=current_user,
        target=f"pat:{pat.name}",
        details=f"duration={data.duration}",
        ip_address=client_ip(request),
    )

    return PatCreateResponse(token=raw_token, pat=PatResponse.model_validate(pat))


@router.delete("/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_token(
    token_id: int,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Revoke (delete) one of the current user's Personal Access Tokens."""
    name = await pat_service.revoke_token(db, current_user.id, token_id)

    await log_event(
        db, "pat.revoked", actor=current_user, target=f"pat:{name}", ip_address=client_ip(request)
    )
