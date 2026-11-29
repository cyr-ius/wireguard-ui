"""Global settings router."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import get_current_admin
from ..database import get_db
from ..models import User
from ..proxy import client_ip
from ..schemas import SettingsResponse, SettingsUpdate
from ..services.audit import log_event
from ..services.settings import SETTINGS_DEFAULTS, get_or_create_settings

router = APIRouter()


@router.get("", response_model=SettingsResponse)
async def get_settings(
    _: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SettingsResponse:
    """Return the current global settings."""
    return await get_or_create_settings(db)


@router.patch("", response_model=SettingsResponse)
async def update_settings(
    data: SettingsUpdate,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SettingsResponse:
    """Partially update global settings."""
    s = await get_or_create_settings(db)
    s.sqlmodel_update(data.model_dump(exclude_unset=True))
    db.add(s)
    await db.commit()
    await db.refresh(s)
    await log_event(
        db, "global_settings.updated", actor=current_admin, ip_address=client_ip(request)
    )
    return s


@router.delete("/reset", status_code=204)
async def reset_settings(
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Reset global network settings to their defaults."""
    s = await get_or_create_settings(db)
    s.sqlmodel_update(SETTINGS_DEFAULTS)
    db.add(s)
    await db.commit()
    await db.refresh(s)
    await log_event(db, "global_settings.reset", actor=current_admin, ip_address=client_ip(request))
