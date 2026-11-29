"""Audit log router — read-only, admin only."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import get_current_admin
from ..database import get_db
from ..models import User
from ..schemas import AuditListQuery, AuditLogPage
from ..services import audit as audit_service

router = APIRouter()


@router.get("", response_model=AuditLogPage)
async def list_audit_events(
    _: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    query: Annotated[AuditListQuery, Query()],
) -> AuditLogPage:
    """Return a page of audit events, most recent first unless another sort is asked."""
    items, total = await audit_service.list_events(db, query)
    return AuditLogPage(items=list(items), total=total)
