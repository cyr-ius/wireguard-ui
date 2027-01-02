"""Authentication routes: password policy and forced password change."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from backend.app.auth import ACCESS_COOKIE, ALGORITHM, SECRET_KEY
from backend.app.database import AsyncSessionLocal
from backend.app.exceptions import TooManyRequestsError, UnauthorizedError
from backend.app.services import auth as auth_service
from backend.app.services.auth import LOCKOUT_MAX_FAILURES, LOCKOUT_USERNAME_MAX_FAILURES

from .conftest import PASSWORD, ClientFactory, create_user

pytestmark = pytest.mark.anyio


async def test_change_password_enforces_the_policy(api: ClientFactory) -> None:
    await create_user("erin")
    client = await api("erin")

    weak = await client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "weak-secret"},
    )
    strong = await client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "Another-strong-pw-2"},
    )

    assert weak.status_code == 422
    assert "weak-secret" not in weak.text  # a refused password is never echoed
    assert strong.status_code == 204


async def test_login_locks_the_username_after_repeated_failures(api: ClientFactory) -> None:
    await create_user("grace")
    client = await api()
    wrong = {"username": "grace", "password": "Wrong-password-1"}
    right = {"username": "grace", "password": PASSWORD}

    failures = [
        (await client.post("/api/auth/login", json=wrong)).status_code
        for _ in range(LOCKOUT_MAX_FAILURES)
    ]
    locked = await client.post("/api/auth/login", json=right)
    # An unknown username is locked the same way: the answer reveals nothing.
    for _ in range(LOCKOUT_MAX_FAILURES):
        await client.post("/api/auth/login", json={**wrong, "username": "nobody"})
    unknown = await client.post("/api/auth/login", json={**wrong, "username": "nobody"})

    assert failures == [401] * LOCKOUT_MAX_FAILURES
    assert locked.status_code == 429 and int(locked.headers["Retry-After"]) >= 1
    assert unknown.status_code == 429 and unknown.json() == locked.json()


@pytest.mark.parametrize("username", ["nobody", "oidc-user"])
async def test_a_login_without_local_account_costs_a_password_check(
    api: ClientFactory, monkeypatch: pytest.MonkeyPatch, username: str
) -> None:
    await create_user("oidc-user", auth_source="oidc")
    checks: list[str] = []
    real_verify = auth_service.verify_password

    def counting_verify(plain: str, hashed: str) -> bool:
        checks.append(hashed)
        return real_verify(plain, hashed)

    monkeypatch.setattr(auth_service, "verify_password", counting_verify)
    client = await api()

    response = await client.post(
        "/api/auth/login", json={"username": username, "password": "Wrong-password-1"}
    )

    # Same answer and same bcrypt work as a wrong password: no timing oracle.
    assert response.status_code == 401
    assert len(checks) == 1 and checks[0].startswith("$2")


async def test_forced_password_change_blocks_the_api_until_done(
    api: ClientFactory,
) -> None:
    await create_user("frank", must_change_password=True)
    client = await api("frank")
    change = "/api/auth/change-password"

    assert (await client.get("/api/auth/me")).json()["must_change_password"] is True
    assert (await client.get("/api/pat")).status_code == 403
    # Typing the current password again does not lift the obligation.
    same = await client.post(change, json={"current_password": PASSWORD, "new_password": PASSWORD})
    assert same.status_code == 400

    new = {"current_password": PASSWORD, "new_password": "Brand-new-pass-3"}
    assert (await client.post(change, json=new)).status_code == 204
    assert (await client.get("/api/pat")).status_code == 200
    assert (await client.get("/api/auth/me")).json()["must_change_password"] is False


async def test_the_theme_is_remembered_per_user(api: ClientFactory) -> None:
    await create_user("hana")
    hana = await api("hana")

    saved = await hana.put("/api/auth/me/theme", json={"theme": "dark"})
    refused = await hana.put("/api/auth/me/theme", json={"theme": "pink"})
    anonymous = await (await api()).put("/api/auth/me/theme", json={"theme": "dark"})
    # A new session, on another device, gets the theme back.
    again = await (await api()).post(
        "/api/auth/login", json={"username": "hana", "password": PASSWORD}
    )

    assert (saved.status_code, refused.status_code, anonymous.status_code) == (204, 422, 401)
    assert again.json()["user"]["theme"] == "dark"


async def test_logout_revokes_a_copy_of_the_session_cookie(api: ClientFactory) -> None:
    await create_user("ivan")
    client = await api("ivan")
    stolen = await api()
    stolen.cookies.set(ACCESS_COOKIE, client.cookies[ACCESS_COOKIE], domain="testserver.local")

    assert (await stolen.get("/api/auth/me")).status_code == 200
    assert (await client.post("/api/auth/logout")).status_code == 204
    assert (await stolen.get("/api/auth/me")).status_code == 401


async def test_a_password_change_ends_the_other_sessions_only(api: ClientFactory) -> None:
    await create_user("judy")
    current = await api("judy")
    other = await api("judy")

    change = {"current_password": PASSWORD, "new_password": "Changed-password-4"}
    assert (await current.post("/api/auth/change-password", json=change)).status_code == 204

    assert (await current.get("/api/auth/me")).status_code == 200
    assert (await other.get("/api/auth/me")).status_code == 401


async def test_a_session_token_without_session_id_is_refused(api: ClientFactory) -> None:
    await create_user("kim")
    # A token signed with the right key, as issued before the "sid" claim.
    legacy = jwt.encode(
        {"sub": "kim", "exp": datetime.now(UTC) + timedelta(minutes=5)},
        SECRET_KEY,
        algorithm=ALGORITHM,
    )
    client = await api()

    response = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {legacy}"})

    assert response.status_code == 401


async def test_a_lockout_from_one_address_does_not_lock_out_the_owner() -> None:
    await create_user("lena")
    attacker, owner = "198.51.100.7", "192.0.2.10"

    async with AsyncSessionLocal() as db:
        for _ in range(LOCKOUT_MAX_FAILURES):
            with pytest.raises(UnauthorizedError):
                await auth_service.authenticate_user(db, "lena", "Wrong-password-1", attacker)
        with pytest.raises(TooManyRequestsError):
            await auth_service.authenticate_user(db, "lena", PASSWORD, attacker)

        user = await auth_service.authenticate_user(db, "lena", PASSWORD, owner)

    assert user.username == "lena"


async def test_failures_from_many_addresses_lock_the_username() -> None:
    await create_user("mona")

    async with AsyncSessionLocal() as db:
        for n in range(LOCKOUT_USERNAME_MAX_FAILURES):
            with pytest.raises(UnauthorizedError):
                await auth_service.authenticate_user(db, "mona", "Wrong-password-1", f"10.0.0.{n}")
        with pytest.raises(TooManyRequestsError):
            await auth_service.authenticate_user(db, "mona", PASSWORD, "192.0.2.99")


async def test_guessing_the_current_password_locks_like_a_login(api: ClientFactory) -> None:
    await create_user("heidi")
    client = await api("heidi")
    change = "/api/auth/change-password"
    wrong = {"current_password": "Wrong-password-1", "new_password": "Another-strong-pw-2"}

    guesses = [
        (await client.post(change, json=wrong)).status_code for _ in range(LOCKOUT_MAX_FAILURES)
    ]
    locked = await client.post(change, json={**wrong, "current_password": PASSWORD})

    assert guesses == [400] * LOCKOUT_MAX_FAILURES
    assert locked.status_code == 429
