"""Rate limiting: counters live in the database, shared by every worker."""

from __future__ import annotations

import asyncio

import pytest
from sqlmodel import select

from backend.app.config import app_settings
from backend.app.database import AsyncSessionLocal
from backend.app.models import RateLimitCounter
from backend.app.services import rate_limit

from .conftest import ClientFactory

pytestmark = pytest.mark.anyio

WINDOW = 60
NOW = 6_000_020.0  # 20 s into a window (6_000_000 is a multiple of 60)


async def test_limit_per_key_and_window() -> None:
    async with AsyncSessionLocal() as db:
        hits = [await rate_limit.hit(db, "auth:1.2.3.4", 2, WINDOW, NOW) for _ in range(3)]
        other = await rate_limit.hit(db, "auth:5.6.7.8", 2, WINDOW, NOW)
        next_window = await rate_limit.hit(db, "auth:1.2.3.4", 2, WINDOW, NOW + WINDOW)
        keys = (await db.exec(select(RateLimitCounter.key))).all()

    # Third hit refused until the end of the window (40 s left).
    assert hits == [None, None, 40]
    assert other is None
    assert next_window is None
    # The counter of the finished window was dropped when the new one started.
    assert keys == ["auth:1.2.3.4"]


async def test_new_window_keeps_the_counters_of_other_scopes() -> None:
    async with AsyncSessionLocal() as db:
        await rate_limit.hit(db, "lockout:alice", 5, 900, NOW)
        await rate_limit.hit(db, "global:1.2.3.4", 10, WINDOW, NOW + WINDOW)
        keys = sorted((await db.exec(select(RateLimitCounter.key))).all())

    # A 60 s window starting must not wipe a 15 min lockout counter.
    assert keys == ["global:1.2.3.4", "lockout:alice"]


async def test_overlong_key_is_truncated() -> None:
    async with AsyncSessionLocal() as db:
        await rate_limit.hit(db, "global:" + "1" * 500, 10, WINDOW, NOW)
        keys = (await db.exec(select(RateLimitCounter.key))).all()

    assert [len(k) for k in keys] == [rate_limit.KEY_MAX_LENGTH]


async def test_concurrent_hits_are_all_counted() -> None:
    async def one_worker_hit() -> int | None:
        # A session of its own, as in a separate worker.
        async with AsyncSessionLocal() as db:
            return await rate_limit.hit(db, "global:9.9.9.9", 10, WINDOW, NOW)

    results = await asyncio.gather(*(one_worker_hit() for _ in range(20)))

    # No lost update: exactly 10 requests pass, 10 are refused.
    assert results.count(None) == 10
    async with AsyncSessionLocal() as db:
        counter = (await db.exec(select(RateLimitCounter))).one()
    assert counter.count == 20


async def test_login_is_throttled_through_the_database(
    api: ClientFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app_settings, "rate_limit_enabled", True)
    monkeypatch.setattr(app_settings, "rate_limit_auth_max", 2)
    client = await api()
    credentials = {"username": "nobody", "password": "Wrong-password-1"}

    statuses = [(await client.post("/api/auth/login", json=credentials)) for _ in range(3)]

    assert [r.status_code for r in statuses] == [401, 401, 429]
    assert int(statuses[-1].headers["Retry-After"]) >= 1
    async with AsyncSessionLocal() as db:
        counter = (
            await db.exec(select(RateLimitCounter).where(RateLimitCounter.key.startswith("auth:")))
        ).one()
    assert counter.count == 3


@pytest.mark.parametrize(
    ("ip", "key"),
    [
        ("192.0.2.1", "192.0.2.1"),
        ("2001:db8:1:2:aaaa::1", "2001:db8:1:2::/64"),
        ("2001:db8:1:2:bbbb::9", "2001:db8:1:2::/64"),
        ("::ffff:192.0.2.1", "192.0.2.1"),
        ("fe80::1%eth0", "fe80::/64"),
        ("unknown", "unknown"),
    ],
)
def test_an_ipv6_client_is_counted_by_network(ip: str, key: str) -> None:
    assert rate_limit.client_key(ip) == key
