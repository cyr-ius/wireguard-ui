"""Fixed-window rate limiting whose counters live in the database.

Each hit is one atomic upsert (INSERT ... ON CONFLICT DO UPDATE ... RETURNING),
so several Uvicorn workers, or several replicas sharing a PostgreSQL database,
count the same requests without a race.
"""

from __future__ import annotations

import time
from ipaddress import IPv6Address, ip_address, ip_network

from sqlalchemy import case, delete
from sqlalchemy.dialects import postgresql, sqlite
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..models import RateLimitCounter

_TABLE = RateLimitCounter.__table__  # type: ignore[attr-defined]
KEY_MAX_LENGTH = 128


def client_key(ip: str) -> str:
    """Return the value that identifies the client ``ip`` in a counter key.

    An IPv6 client usually owns a whole /64 and can change address at will: the
    network is counted, not the address. An IPv4-mapped address counts as IPv4.
    """
    try:
        address = ip_address(ip)
    except ValueError:
        return ip
    if not isinstance(address, IPv6Address):
        return ip
    if address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)
    return str(ip_network((int(address), 64), strict=False))


async def hit(
    db: AsyncSession, key: str, limit: int, window: int, now: float | None = None
) -> int | None:
    """Count one request for ``key``; return the seconds to wait once over ``limit``."""
    now = time.time() if now is None else now
    # The client IP may come from X-Forwarded-For: keep the key within its column.
    key = key[:KEY_MAX_LENGTH]
    window_start = int(now // window) * window

    insert = postgresql.insert if db.bind.dialect.name == "postgresql" else sqlite.insert
    stmt = insert(_TABLE).values(key=key, window_start=window_start, count=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=[_TABLE.c.key],
        set_={
            # Same window: one more hit. New window: start again at 1.
            "count": case((_TABLE.c.window_start == window_start, _TABLE.c.count + 1), else_=1),
            "window_start": window_start,
        },
    ).returning(_TABLE.c.count)
    count = (await db.execute(stmt)).scalar_one()

    if count == 1:
        # A window starts for this key: drop the finished windows of the same scope.
        # Scopes use different window lengths, so other scopes are left alone.
        await db.execute(
            delete(_TABLE).where(
                _TABLE.c.key.startswith(_scope(key), autoescape=True),
                _TABLE.c.window_start < window_start,
            )
        )
    await db.commit()

    if count > limit:
        return max(int(window_start + window - now), 1)
    return None


async def blocked_for(
    db: AsyncSession, key: str, limit: int, window: int, now: float | None = None
) -> int | None:
    """Return the seconds to wait when ``key`` already reached ``limit``, without counting."""
    now = time.time() if now is None else now
    key = key[:KEY_MAX_LENGTH]
    window_start = int(now // window) * window
    count = (
        await db.execute(
            select(_TABLE.c.count).where(_TABLE.c.key == key, _TABLE.c.window_start == window_start)
        )
    ).scalar_one_or_none()
    if count is not None and count >= limit:
        return max(int(window_start + window - now), 1)
    return None


async def reset(db: AsyncSession, key: str) -> None:
    """Forget the counter of ``key``."""
    await db.exec(delete(_TABLE).where(_TABLE.c.key == key[:KEY_MAX_LENGTH]))
    await db.commit()


async def reset_prefix(db: AsyncSession, prefix: str) -> None:
    """Forget every counter whose key starts with ``prefix``."""
    await db.exec(delete(_TABLE).where(_TABLE.c.key.startswith(prefix, autoescape=True)))
    await db.commit()


def _scope(key: str) -> str:
    """Return the scope prefix of a key (``auth:`` of ``auth:1.2.3.4``)."""
    return key.split(":", 1)[0] + ":"
