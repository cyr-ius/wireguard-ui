"""User management: admin-only routes, password policy on created and updated users."""

from __future__ import annotations

import httpx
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
async def test_management_routes_require_the_admin_role(api: ClientFactory, path: str) -> None:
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
    updated = await admin.patch(f"/api/users/{user.id}", json={"password": "longbutnosymbol1A"})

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


async def _admin_and_its_id(api: ClientFactory) -> tuple[httpx.AsyncClient, int]:
    """Return a client of the seeded administrator, the only active admin, and its id."""
    await set_password(app_settings.admin_username)
    admin = await api(app_settings.admin_username)
    me = (await admin.get("/api/auth/me")).json()
    return admin, me["id"]


async def test_the_last_active_admin_cannot_be_demoted_deactivated_or_deleted(
    api: ClientFactory,
) -> None:
    admin, admin_id = await _admin_and_its_id(api)
    roles = {r["name"]: r["id"] for r in (await admin.get("/api/users/utils/roles")).json()}

    demoted = await admin.patch(f"/api/users/{admin_id}", json={"role_ids": [roles["user"]]})
    deactivated = await admin.patch(f"/api/users/{admin_id}", json={"active": False})

    assert demoted.status_code == 400
    assert deactivated.status_code == 400
    assert (await admin.get(f"/api/users/{admin_id}")).json()["active"] is True


async def test_an_admin_cannot_delete_their_own_account(api: ClientFactory) -> None:
    admin, admin_id = await _admin_and_its_id(api)

    assert (await admin.delete(f"/api/users/{admin_id}")).status_code == 400
    assert (await admin.get(f"/api/users/{admin_id}")).status_code == 200


async def test_an_admin_deletes_another_user(api: ClientFactory) -> None:
    admin, _ = await _admin_and_its_id(api)
    user = await create_user("dave")

    assert (await admin.delete(f"/api/users/{user.id}")).status_code == 204
    assert (await admin.get(f"/api/users/{user.id}")).status_code == 404


async def test_the_identity_of_an_oidc_account_cannot_be_changed(api: ClientFactory) -> None:
    admin, _ = await _admin_and_its_id(api)
    user = await create_user("erin", auth_source="oidc")

    response = await admin.patch(f"/api/users/{user.id}", json={"email": "other@example.com"})

    assert response.status_code == 422
    assert (await admin.get(f"/api/users/{user.id}")).json()["email"] == "erin@example.test"


async def test_username_and_email_must_be_unique(api: ClientFactory) -> None:
    admin, _ = await _admin_and_its_id(api)
    await create_user("frank")
    body = {"password": "Admin-chosen-pw-4", "role_ids": [2]}

    same_name = await admin.post(
        "/api/users", json={**body, "username": "frank", "email": "new@example.com"}
    )
    same_email = await admin.post(
        "/api/users", json={**body, "username": "frankie", "email": "frank@example.test"}
    )

    assert same_name.status_code == 422
    assert same_email.status_code == 422


async def test_users_are_listed_by_page(api: ClientFactory) -> None:
    admin, _ = await _admin_and_its_id(api)
    for name in ("u1", "u2", "u3"):
        await create_user(name)

    first = (await admin.get("/api/users", params={"limit": 2, "offset": 0})).json()
    last = (await admin.get("/api/users", params={"limit": 2, "offset": 2})).json()

    assert first["total"] == last["total"] == 4  # with the seeded administrator
    assert len(first["items"]) == 2
    assert len(last["items"]) == 2
    assert not {u["id"] for u in first["items"]} & {u["id"] for u in last["items"]}
    assert all("hashed_password" not in u for u in first["items"])
    assert (await admin.get("/api/users", params={"limit": 501})).status_code == 422


async def test_users_are_sorted_searched_and_filtered(api: ClientFactory) -> None:
    admin, _ = await _admin_and_its_id(api)
    await create_user("alice_ops")
    await create_user("bobby")
    inactive = await create_user("carl")
    await admin.patch(f"/api/users/{inactive.id}", json={"active": False})

    async def names(**params: str) -> list[str]:
        page = (await admin.get("/api/users", params=params)).json()
        return [u["username"] for u in page["items"]]

    assert await names(sort="username", order="desc") == ["carl", "bobby", "alice_ops", "admin"]
    assert await names(search="BOB") == ["bobby"]
    # "_" is a literal underscore, not the LIKE wildcard for any character.
    assert await names(search="e_o") == ["alice_ops"]
    assert await names(search="%") == []
    assert await names(active="false") == ["carl"]
    assert await names(role="admin") == ["admin"]
    assert (await admin.get("/api/users", params={"sort": "hashed_password"})).status_code == 422
    assert (await admin.get("/api/users", params={"search": "x" * 101})).status_code == 422
