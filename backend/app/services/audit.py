"""Audit log service: record and prune security-relevant actions."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta

from sqlmodel import delete, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..config import app_settings
from ..models import AuditLog, User, utc_now
from ..schemas import AuditListQuery
from .listing import contains_text, sorted_by


async def log_event(
    db: AsyncSession,
    action: str,
    *,
    actor: User | str | None = None,
    target: str | None = None,
    details: str | None = None,
    ip_address: str | None = None,
    success: bool = True,
) -> None:
    """Insert an audit event and commit it, then prune old/excess events.

    Committed independently of the caller's own transaction so an audit trail
    is recorded even if the caller commits later or the action itself fails.
    """
    actor_username = actor.username if isinstance(actor, User) else actor

    entry = AuditLog(
        action=action,
        actor_username=actor_username,
        target=target,
        details=details,
        ip_address=ip_address,
        success=success,
    )
    db.add(entry)
    await db.commit()

    await _prune(db)


async def _prune(db: AsyncSession) -> None:
    """Delete audit events beyond the configured retention window or count."""
    cutoff = utc_now() - timedelta(days=app_settings.audit_retention_days)
    await db.exec(delete(AuditLog).where(AuditLog.created_at < cutoff))  # type: ignore[arg-type]

    total = (await db.exec(select(func.count()).select_from(AuditLog))).one()
    excess = total - app_settings.audit_max_events
    if excess > 0:
        oldest_ids = (
            await db.exec(
                select(AuditLog.id).order_by(AuditLog.created_at).limit(excess)  # type: ignore[arg-type]
            )
        ).all()
        if oldest_ids:
            await db.exec(delete(AuditLog).where(AuditLog.id.in_(oldest_ids)))  # type: ignore[union-attr]

    await db.commit()


async def list_events(db: AsyncSession, query: AuditListQuery) -> tuple[Sequence[AuditLog], int]:
    """Return a page of audit events and the count of the matching events."""
    conditions = []
    if query.search:
        conditions.append(
            contains_text(
                [AuditLog.action, AuditLog.actor_username, AuditLog.target, AuditLog.ip_address],
                query.search,
            )
        )
    if query.action:
        conditions.append(AuditLog.action == query.action)
    if query.success is not None:
        conditions.append(AuditLog.success == query.success)

    total = (await db.exec(select(func.count()).select_from(AuditLog).where(*conditions))).one()
    page = sorted_by(
        select(AuditLog).where(*conditions), getattr(AuditLog, query.sort), query.order, AuditLog.id
    )
    return (await db.exec(page.offset(query.offset).limit(query.limit))).all(), total
