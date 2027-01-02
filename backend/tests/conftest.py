"""Shared fixtures: an isolated environment, a fresh database and API clients.

The application reads its settings when it is imported, so the environment is
reset here, before any ``backend.app`` import: the developer's ``.env`` and
shell variables never reach the tests.
"""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncIterator, Callable, Coroutine
from pathlib import Path
from typing import Any

import pytest

_KEPT_VARIABLES = ("PATH", "HOME", "LANG", "TMPDIR", "TEMP", "TMP", "VIRTUAL_ENV")
_KEPT_PREFIXES = ("LC_", "PYTHON", "UV_", "PYTEST_")

TEST_DIR = Path(tempfile.mkdtemp(prefix="wireguard-ui-tests-"))

for _name in list(os.environ):
    if _name not in _KEPT_VARIABLES and not _name.startswith(_KEPT_PREFIXES):
        del os.environ[_name]
os.environ.update(
    {
        "DATA_DIR": str(TEST_DIR),
        "DATABASE_URL": f"sqlite+aiosqlite:///{TEST_DIR}/test.db",
        "SECRET_KEY": "test-only-secret-key-" + "x" * 32,
        "BCRYPT_ROUNDS": "4",
        "RATE_LIMIT_ENABLED": "false",
        "WG_AUTOSTART": "false",
    }
)
# The settings are read at import: from a directory without the developer's .env.
_INVOCATION_DIR = Path.cwd()
os.chdir(TEST_DIR)

import httpx
from sqlmodel import SQLModel, select

from backend.app import models  # noqa: F401  (registers the tables)
from backend.app.auth import CSRF_COOKIE, CSRF_HEADER
from backend.app.database import AsyncSessionLocal, engine
from backend.app.main import app
from backend.app.models import Role, User
from backend.app.services.oidc import clear_metadata
from backend.app.services.passwords import hash_password
from backend.app.services.seed import seed_initial_data

os.chdir(_INVOCATION_DIR)

PASSWORD = "Test-password-1"

ClientFactory = Callable[[str | None], Coroutine[Any, Any, httpx.AsyncClient]]


@pytest.fixture
def anyio_backend() -> str:
    """Run the async tests on asyncio only."""
    return "asyncio"


@pytest.fixture(autouse=True)
async def database(anyio_backend: str) -> AsyncIterator[None]:
    """Give every test an empty schema, seeded as on a first start."""
    async with engine.begin() as conn:
        await conn.run_sync(SQLModel.metadata.drop_all)
        await conn.run_sync(SQLModel.metadata.create_all)
    await seed_initial_data()
    clear_metadata()
    yield
    await engine.dispose()


async def create_user(
    username: str,
    *,
    role: str = "user",
    auth_source: str = "local",
    must_change_password: bool = False,
) -> User:
    """Create an active user with the role ``role`` and the password ``PASSWORD``."""
    async with AsyncSessionLocal() as db:
        db_role = (await db.exec(select(Role).where(Role.name == role))).one()
        user = User.model_validate(
            {
                "username": username,
                "email": f"{username}@example.test",
                "hashed_password": hash_password(PASSWORD),
                "active": True,
                "auth_source": auth_source,
                "must_change_password": must_change_password,
            }
        )
        user.roles = [db_role]
        db.add(user)
        await db.commit()
        await db.refresh(user)
        return user


async def set_password(username: str, password: str = PASSWORD) -> None:
    """Set the password of an existing account (the seeded admin has none)."""
    async with AsyncSessionLocal() as db:
        user = (await db.exec(select(User).where(User.username == username))).one()
        user.hashed_password = hash_password(password)
        db.add(user)
        await db.commit()


@pytest.fixture
async def api() -> AsyncIterator[ClientFactory]:
    """Return a factory of API clients, logged in as ``username`` or anonymous."""
    clients: list[httpx.AsyncClient] = []

    async def make(username: str | None = None) -> httpx.AsyncClient:
        client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://testserver"
        )
        clients.append(client)
        if username is not None:
            response = await client.post(
                "/api/auth/login", json={"username": username, "password": PASSWORD}
            )
            assert response.status_code == 200, response.text
            client.headers[CSRF_HEADER] = client.cookies[CSRF_COOKIE]
        return client

    yield make
    for client in clients:
        await client.aclose()
