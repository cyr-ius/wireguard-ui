"""WireGuard clients: admin-only CRUD, unique values, configuration and email."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from sqlmodel import select

from backend.app.config import app_settings
from backend.app.database import AsyncSessionLocal
from backend.app.models import AuditLog, SmtpSettings, WireGuardClient, WireGuardServer
from backend.app.routers import clients as clients_router
from backend.app.services import clients as clients_service

from .conftest import ClientFactory, create_user, set_password

pytestmark = pytest.mark.anyio

CLIENT = {"name": "laptop", "email": "laptop@example.com", "allocated_ips": "10.0.0.2/32"}
GENERATED_PSK = "G" * 43 + "="
GIVEN_PSK = "A" * 43 + "="


@pytest.fixture
def wireguard(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace the wg commands; return the calls made to reload the peers."""
    calls: list[str] = []

    async def keypair() -> dict[str, str]:
        return {"private_key": "private", "public_key": f"public-{len(calls)}"}

    async def record(name: str) -> None:
        calls.append(name)

    async def preshared_key() -> str:
        return GENERATED_PSK

    monkeypatch.setattr(clients_service, "generate_keypair", keypair)
    monkeypatch.setattr(clients_service, "generate_preshared_key", preshared_key)
    monkeypatch.setattr(clients_service, "write_server_config", lambda: record("write"))
    monkeypatch.setattr(clients_service, "reload_peers", lambda: record("reload"))
    return calls


@pytest.fixture
def sent_emails(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    """Replace the email sender; return the arguments of every email sent."""
    sent: list[tuple[Any, ...]] = []

    async def send(*args: Any) -> None:
        sent.append(args)

    monkeypatch.setattr(clients_router, "send_client_config_email", send)
    return sent


async def _admin(api: ClientFactory) -> httpx.AsyncClient:
    await set_password(app_settings.admin_username)
    return await api(app_settings.admin_username)


async def _configure(*, smtp: bool) -> None:
    """Save a WireGuard server and, when ``smtp``, an SMTP relay."""
    async with AsyncSessionLocal() as db:
        db.add(
            WireGuardServer(
                address="10.0.0.1/24", listen_port=51820, private_key="spriv", public_key="spub"
            )
        )
        if smtp:
            settings = (await db.exec(select(SmtpSettings))).one()
            settings.sqlmodel_update({"server": "smtp.example.com", "port": 587})
            db.add(settings)
        await db.commit()


async def test_client_routes_require_the_admin_role(api: ClientFactory) -> None:
    await create_user("bob")

    assert (await (await api()).post("/api/clients", json=CLIENT)).status_code == 401
    assert (await (await api("bob")).post("/api/clients", json=CLIENT)).status_code == 403
    assert (await (await api("bob")).delete("/api/clients/1")).status_code == 403


async def test_create_update_and_delete_reload_the_peers(
    api: ClientFactory, wireguard: list[str]
) -> None:
    admin = await _admin(api)

    created = await admin.post("/api/clients", json=CLIENT)
    client_id = created.json()["id"]
    updated = await admin.patch(f"/api/clients/{client_id}", json={"name": "phone"})
    deleted = await admin.delete(f"/api/clients/{client_id}")

    assert created.status_code == 201
    assert "private_key" not in created.json()
    assert updated.json()["name"] == "phone"
    assert deleted.status_code == 204
    assert wireguard == ["write", "reload"] * 3
    assert (await admin.get(f"/api/clients/{client_id}")).status_code == 404


async def test_a_disabled_client_is_not_loaded(api: ClientFactory, wireguard: list[str]) -> None:
    admin = await _admin(api)

    assert (await admin.post("/api/clients", json={**CLIENT, "enabled": False})).status_code == 201
    assert wireguard == []


@pytest.mark.parametrize(
    "duplicate",
    [
        {"name": "laptop", "email": "other@example.com", "allocated_ips": "10.0.0.3/32"},
        {"name": "other", "email": "laptop@example.com", "allocated_ips": "10.0.0.3/32"},
        {"name": "other", "email": "other@example.com", "allocated_ips": "10.0.0.2/32"},
    ],
)
async def test_name_email_and_address_are_unique(
    api: ClientFactory, wireguard: list[str], duplicate: dict[str, str]
) -> None:
    admin = await _admin(api)
    await admin.post("/api/clients", json=CLIENT)
    spare = {"name": "spare", "email": "spare@example.com", "allocated_ips": "10.0.0.9/32"}
    spare_id = (await admin.post("/api/clients", json=spare)).json()["id"]
    # Only the value taken from CLIENT may collide: patch that field alone.
    taken = {key: value for key, value in duplicate.items() if CLIENT[key] == value}

    assert (await admin.post("/api/clients", json=duplicate)).status_code == 422
    assert (await admin.patch(f"/api/clients/{spare_id}", json=taken)).status_code == 422


async def test_unknown_client_is_a_404(api: ClientFactory, wireguard: list[str]) -> None:
    admin = await _admin(api)

    assert (await admin.get("/api/clients/999")).status_code == 404
    assert (await admin.patch("/api/clients/999", json={"name": "x"})).status_code == 404
    assert (await admin.delete("/api/clients/999")).status_code == 404
    assert (await admin.get("/api/clients/999/config")).status_code == 404
    assert wireguard == []


async def test_config_needs_a_configured_server(api: ClientFactory, wireguard: list[str]) -> None:
    admin = await _admin(api)
    client_id = (await admin.post("/api/clients", json=CLIENT)).json()["id"]

    assert (await admin.get(f"/api/clients/{client_id}/config")).status_code == 400

    await _configure(smtp=False)
    response = await admin.get(f"/api/clients/{client_id}/config")

    assert response.status_code == 200
    assert "[Interface]" in response.json()["config"]
    assert response.json()["qr_code_base64"]


async def test_suggest_ip_skips_the_allocated_addresses(
    api: ClientFactory, wireguard: list[str]
) -> None:
    admin = await _admin(api)
    assert (await admin.get("/api/clients/suggest-ip")).json() == {"suggested_ip": None}

    await _configure(smtp=False)
    await admin.post("/api/clients", json=CLIENT)

    suggested = (await admin.get("/api/clients/suggest-ip")).json()["suggested_ip"]
    assert suggested not in (None, "10.0.0.1/32", "10.0.0.2/32")


async def test_send_email_needs_smtp(
    api: ClientFactory, wireguard: list[str], sent_emails: list[tuple[Any, ...]]
) -> None:
    admin = await _admin(api)
    client_id = (await admin.post("/api/clients", json=CLIENT)).json()["id"]
    await _configure(smtp=False)

    response = await admin.post(f"/api/clients/{client_id}/send-email", json={"language": "fr"})

    assert response.status_code == 400
    assert sent_emails == []


async def test_send_email_falls_back_to_a_supported_language(
    api: ClientFactory, wireguard: list[str], sent_emails: list[tuple[Any, ...]]
) -> None:
    admin = await _admin(api)
    await _configure(smtp=True)
    client_id = (await admin.post("/api/clients", json=CLIENT)).json()["id"]

    french = await admin.post(f"/api/clients/{client_id}/send-email", json={"language": "fr"})
    unknown = await admin.post(f"/api/clients/{client_id}/send-email", json={"language": "xx"})

    assert french.status_code == unknown.status_code == 204
    assert [email[-1] for email in sent_emails] == ["fr", "en"]


async def test_create_still_succeeds_when_the_email_cannot_be_sent(
    api: ClientFactory, wireguard: list[str], sent_emails: list[tuple[Any, ...]]
) -> None:
    admin = await _admin(api)

    response = await admin.post("/api/clients", json={**CLIENT, "send_email": True})

    assert response.status_code == 201
    assert sent_emails == []


@pytest.mark.parametrize(
    "oversized",
    [
        {"name": "a" * 256},
        {"preshared_key": "k" * 256},
        {"allowed_ips": ["10.0.0.0/32"] * 65},
        {"name": ""},
        # A line break would add a directive to wg0.conf (PostUp runs as root).
        {"name": "laptop\nPostUp = touch /tmp/pwned"},
        {"preshared_key": "not-a-wireguard-key"},
    ],
    ids=["name", "preshared key", "allowed ips", "empty name", "line break", "bad key"],
)
async def test_values_beyond_the_bounds_are_refused(
    api: ClientFactory, wireguard: list[str], oversized: dict[str, Any]
) -> None:
    admin = await _admin(api)
    client_id = (await admin.post("/api/clients", json=CLIENT)).json()["id"]

    assert (await admin.post("/api/clients", json={**CLIENT, **oversized})).status_code == 422
    assert (await admin.patch(f"/api/clients/{client_id}", json=oversized)).status_code == 422


async def test_clients_are_listed_by_page_with_the_enabled_count(
    api: ClientFactory, wireguard: list[str]
) -> None:
    admin = await _admin(api)
    for index in range(3):
        await admin.post(
            "/api/clients",
            json={
                "name": f"peer-{index}",
                "email": f"peer-{index}@example.com",
                "allocated_ips": f"10.0.0.{index + 2}/32",
                "enabled": index != 0,
            },
        )

    page = (await admin.get("/api/clients", params={"limit": 2})).json()

    assert [c["name"] for c in page["items"]] == ["peer-0", "peer-1"]
    assert page["total"] == 3
    assert page["enabled"] == 2
    assert (await admin.get("/api/clients", params={"offset": -1})).status_code == 422


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ({}, GENERATED_PSK),
        ({"preshared_key": ""}, GENERATED_PSK),
        ({"preshared_key": GIVEN_PSK}, GIVEN_PSK),
        ({"generate_preshared_key": False}, ""),
    ],
    ids=["omitted", "empty", "given", "opt out"],
)
async def test_preshared_key_on_creation(
    api: ClientFactory, wireguard: list[str], extra: dict[str, Any], expected: str
) -> None:
    admin = await _admin(api)

    response = await admin.post("/api/clients", json=CLIENT | extra)

    assert response.is_success, response.text
    assert "preshared_key" not in response.json()
    assert response.json()["preshared_key_set"] is bool(expected)
    async with AsyncSessionLocal() as db:
        assert (await db.exec(select(WireGuardClient.preshared_key))).one() == expected


async def test_an_update_keeps_the_preshared_key_unless_it_is_emptied(
    api: ClientFactory, wireguard: list[str]
) -> None:
    admin = await _admin(api)
    client_id = (await admin.post("/api/clients", json=CLIENT)).json()["id"]

    renamed = await admin.patch(f"/api/clients/{client_id}", json={"name": "phone"})
    emptied = await admin.patch(f"/api/clients/{client_id}", json={"preshared_key": ""})

    assert renamed.json()["preshared_key_set"] is True
    assert emptied.json()["preshared_key_set"] is False


async def test_every_config_leaving_the_server_is_audited(
    api: ClientFactory, wireguard: list[str], sent_emails: list[tuple[Any, ...]]
) -> None:
    admin = await _admin(api)
    await _configure(smtp=True)
    client_id = (await admin.post("/api/clients", json={**CLIENT, "send_email": True})).json()["id"]
    await admin.get(f"/api/clients/{client_id}/config")
    await admin.post(f"/api/clients/{client_id}/send-email", json={"language": "en"})

    async with AsyncSessionLocal() as db:
        events = (await db.exec(select(AuditLog).where(AuditLog.target == "client:laptop"))).all()
    assert [(e.action, e.details) for e in events] == [
        ("client.created", "config emailed"),
        ("client.config_exported", None),
        ("client.config_emailed", None),
    ]
