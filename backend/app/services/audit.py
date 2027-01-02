"""Audit log service: record and prune security-relevant actions."""

from __future__ import annotations

import json
import logging
import socket
import ssl
import sys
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
    The actor may be any text typed in the login form: every field is bounded.
    """
    actor_username = actor.username if isinstance(actor, User) else actor

    entry = AuditLog(
        action=action,
        actor_username=_bounded(actor_username, 255),
        target=_bounded(target, 255),
        details=details,
        ip_address=_bounded(ip_address, 64),
        success=success,
    )
    db.add(entry)
    await db.commit()
    _send_to_syslog(entry)

    await _prune(db)


def _bounded(value: str | None, max_length: int) -> str | None:
    """Cut ``value`` to the size of its column, which SQLite does not enforce."""
    return None if value is None else value[:max_length]


SYSLOG_TLS_PORT = 6514
SYSLOG_PORT = 514
SYSLOG_TIMEOUT_SECONDS = 5


class TlsSyslogHandler(logging.Handler):
    """Send records to a syslog server over TLS (RFC 5425), octet-counted frames.

    The certificate of the server and its host name are always verified. The
    connection opens at the first record and reopens once when it was lost.
    """

    def __init__(self, host: str, port: int, context: ssl.SSLContext) -> None:
        """Remember where to send; nothing is connected yet."""
        super().__init__()
        self.host = host
        self.port = port
        self.context = context
        self.sock: ssl.SSLSocket | None = None

    def _connect(self) -> ssl.SSLSocket:
        raw = socket.create_connection((self.host, self.port), timeout=SYSLOG_TIMEOUT_SECONDS)
        try:
            return self.context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise

    def emit(self, record: logging.LogRecord) -> None:
        """Send one frame: "<length> <PRI>message"."""
        try:
            severity = SysLogHandler.priority_names[
                SysLogHandler.priority_map.get(record.levelname, "warning")
            ]
            priority = (SysLogHandler.LOG_AUTH << 3) | severity
            payload = f"<{priority}>{self.format(record)}".encode()
            frame = f"{len(payload)} ".encode() + payload
            for attempt in (1, 2):
                try:
                    if self.sock is None:
                        self.sock = self._connect()
                    self.sock.sendall(frame)
                    return
                except OSError:
                    self._drop()
                    if attempt == 2:
                        raise
        except Exception:
            self.handleError(record)

    def handleError(self, record: logging.LogRecord) -> None:  # noqa: N802 (logging API)
        """Log one line instead of a traceback: the server is unreachable or untrusted."""
        error = sys.exc_info()[1]
        logger.warning("Audit event not sent to syslog %s:%s: %s", self.host, self.port, error)

    def _drop(self) -> None:
        if self.sock is not None:
            self.sock.close()
            self.sock = None

    def close(self) -> None:
        """Close the connection with the handler."""
        self._drop()
        super().close()


def _tls_context() -> ssl.SSLContext:
    """Return a client context that verifies the server certificate and host name."""
    ca_file = app_settings.audit_syslog_ca_file
    context = ssl.create_default_context(cafile=str(ca_file) if ca_file else None)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def _syslog_handler(host: str) -> logging.Handler:
    """Return the handler of AUDIT_SYSLOG_PROTOCOL (udp, tcp or tls)."""
    protocol = app_settings.audit_syslog_protocol
    default_port = SYSLOG_TLS_PORT if protocol == "tls" else SYSLOG_PORT
    port = app_settings.audit_syslog_port or default_port
    if protocol == "tls":
        handler: logging.Handler = TlsSyslogHandler(host, port, _tls_context())
        handler.setFormatter(logging.Formatter("wireguard-ui: %(message)s"))
        return handler
    tcp = protocol == "tcp"
    syslog = SysLogHandler(
        address=(host, port),
        facility=SysLogHandler.LOG_AUTH,
        socktype=socket.SOCK_STREAM if tcp else socket.SOCK_DGRAM,
    )
    syslog.setFormatter(logging.Formatter("wireguard-ui: %(message)s"))
    if tcp:
        # Syslog over TCP frames each message with a line feed (RFC 6587).
        syslog.append_nul = False
        syslog.setFormatter(logging.Formatter("wireguard-ui: %(message)s\n"))
    return syslog


@cache
def _syslog_logger() -> logging.Logger | None:
    """Return the logger that forwards audit events to AUDIT_SYSLOG_HOST, if set.

    Events go through a queue drained by a background thread, so a slow or
    unreachable syslog server never delays a request. Built once per process.
    """
    host = app_settings.audit_syslog_host
    if not host:
        return None
    try:
        handler = _syslog_handler(host)
    except OSError, ssl.SSLError:
        logger.warning("Audit events are not sent: cannot set up syslog to %s", host)
        return None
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
