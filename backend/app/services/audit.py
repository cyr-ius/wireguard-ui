"""Audit log service: record and prune security-relevant actions."""

from __future__ import annotations

import json
import logging
import socket
from collections.abc import Sequence
from datetime import timedelta
from functools import cache
from logging.handlers import QueueHandler, QueueListener, SysLogHandler
from queue import SimpleQueue

from sqlmodel import delete, func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..config import app_settings
from ..models import AuditLog, User, utc_now
from ..schemas import AuditListQuery
from .listing import contains_text, sorted_by

logger = logging.getLogger(__name__)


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
    _send_to_syslog(entry)

    await _prune(db)


@cache
def _syslog_logger() -> logging.Logger | None:
    """Return the logger that forwards audit events to AUDIT_SYSLOG_HOST, if set.

    Events go through a queue drained by a background thread, so a slow or
    unreachable syslog server never delays a request. Built once per process.
    """
    host = app_settings.audit_syslog_host
    if not host:
        return None
    port = app_settings.audit_syslog_port
    tcp = app_settings.audit_syslog_protocol == "tcp"
    try:
        handler = SysLogHandler(
            address=(host, port),
            facility=SysLogHandler.LOG_AUTH,
            socktype=socket.SOCK_STREAM if tcp else socket.SOCK_DGRAM,
        )
    except OSError:
        logger.warning("Audit events are not sent: cannot reach syslog %s:%s", host, port)
        return None
    handler.setFormatter(logging.Formatter("wireguard-ui: %(message)s"))
    if tcp:
        # Syslog over TCP frames each message with a line feed (RFC 6587).
        handler.append_nul = False
        handler.setFormatter(logging.Formatter("wireguard-ui: %(message)s\n"))
    queue: SimpleQueue[logging.LogRecord] = SimpleQueue()
    QueueListener(queue, handler).start()
    audit_logger = logging.getLogger("wireguard_ui.audit_syslog")
    audit_logger.handlers = [QueueHandler(queue)]
    audit_logger.setLevel(logging.INFO)
    # Only the syslog server gets these records, not the application log.
    audit_logger.propagate = False
    return audit_logger


def _send_to_syslog(entry: AuditLog) -> None:
    """Forward ``entry`` to syslog as one JSON line (JSON escapes line breaks)."""
    audit_logger = _syslog_logger()
    if audit_logger is None:
        return
    event = {
        "time": entry.created_at.isoformat(),
        "action": entry.action,
        "actor": entry.actor_username,
        "target": entry.target,
        "details": entry.details,
        "ip": entry.ip_address,
        "success": entry.success,
    }
    level = logging.INFO if entry.success else logging.WARNING
    audit_logger.log(level, "%s", json.dumps(event, ensure_ascii=False))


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
