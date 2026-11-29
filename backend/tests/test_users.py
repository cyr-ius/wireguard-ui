"""User management: admin-only routes, password policy on created and updated users."""

from __future__ import annotations

import pytest

from backend.app.config import app_settings

from .conftest import ClientFactory, create_user, set_password

pytestmark = pytest.mark.anyio

# One read route per management domain (AGENTS.md: they all require the admin role).
MANAGEMENT_ROUTES = [
    "/api/clients",
    "/api/server",
    "/api/users",
    "/api/settings",
    "/api/smtp",
    "/api/oidc/settings",
    "/api/audit",
]


@pytest.mark.parametrize("path", MANAGEMENT_ROUTES)
async def test_management_routes_require_the_admin_role(
    api: ClientFactory, path: str
) -> None:
    await create_user("bob")

    assert (await (await api()).get(path)).status_code == 401
    assert (await (await api("bob")).get(path)).status_code == 403


async def test_admin_cannot_set_a_weak_password(api: ClientFactory) -> None:
    await set_password(app_settings.admin_username)
    admin = await api(app_settings.admin_username)
    user = await create_user("carol")

    created = await admin.post(
        "/api/users",
        json={
            "username": "dave",
            "email": "dave@example.com",
            "password": "short",
            "role_ids": [1],
        },
    )
    updated = await admin.patch(
        f"/api/users/{user.id}", json={"password": "longbutnosymbol1A"}
    )

    assert created.status_code == 422
    assert updated.status_code == 422
    for response in (created, updated):
        assert [d["kind"] for d in response.json()["details"]] == ["password"]


async def test_password_set_by_an_admin_must_be_changed(api: ClientFactory) -> None:
    await set_password(app_settings.admin_username)
    admin = await api(app_settings.admin_username)

    created = await admin.post(
        "/api/users",
        json={
            "username": "gina",
            "email": "gina@example.com",
            "password": "Admin-chosen-pw-4",
            "role_ids": [2],
        },
    )

    assert created.status_code == 201
    assert created.json()["must_change_password"] is True
