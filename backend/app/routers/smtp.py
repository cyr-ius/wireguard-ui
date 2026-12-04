"""SMTP/Mail server configuration router — admin only."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request, status
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import get_current_admin
from ..database import get_db
from ..models import User
from ..proxy import client_ip
from ..schemas import SmtpSettingsResponse, SmtpSettingsUpdate, SmtpTestRequest
from ..services import smtp as smtp_service
from ..services.audit import log_event

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("", response_model=SmtpSettingsResponse)
async def get_smtp_settings(
    _: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SmtpSettingsResponse:
    """Return the SMTP settings in force (password excluded) and the locked fields."""
    return smtp_service.build_smtp_response(await smtp_service.get_effective_smtp_settings(db))


@router.put("", response_model=SmtpSettingsResponse)
async def update_smtp_settings(
    payload: SmtpSettingsUpdate,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SmtpSettingsResponse:
    """Update SMTP settings, preserving the password if not provided."""
    smtp = await smtp_service.update_smtp_settings(db, payload)
    # %r: the server name is admin input, a line break in it must not forge a log line.
    logger.info("SMTP settings updated: server=%r, port=%s", smtp.server, smtp.port)
    await log_event(db, "smtp_settings.updated", actor=current_admin, ip_address=client_ip(request))
    return smtp_service.build_smtp_response(smtp)


@router.delete("/reset", response_model=SmtpSettingsResponse)
async def reset_smtp_settings(
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SmtpSettingsResponse:
    """Reset all mail-related settings to their defaults."""
    smtp = await smtp_service.reset_smtp_settings(db)
    await log_event(db, "smtp_settings.reset", actor=current_admin, ip_address=client_ip(request))
    return smtp_service.build_smtp_response(smtp)


@router.post("/test", status_code=status.HTTP_204_NO_CONTENT)
async def test_smtp_settings(
    body: SmtpTestRequest,
    background_tasks: BackgroundTasks,
    _: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Schedule a test email to verify the current SMTP configuration."""
    mailer, message = await smtp_service.build_test_email(db, str(body.recipient))
    background_tasks.add_task(mailer.send_message, message)

    logger.info("SMTP test email scheduled to %r", str(body.recipient))
