"""Audit log router — read-only, admin only."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import get_current_admin
from ..database import get_db
from ..models import User
from ..schemas import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, AuditLogPage
from ..services import audit as audit_service

router = APIRouter()


@router.get("", response_model=AuditLogPage)
async def list_audit_events(
    _: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0)] = 0,
    action: Annotated[str | None, Query()] = None,
) -> AuditLogPage:
    """Return paginated audit log entries, most recent first."""
    items, total = await audit_service.list_events(db, limit=limit, offset=offset, action=action)
    return AuditLogPage(items=list(items), total=total)
