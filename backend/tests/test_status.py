"""Status page: every interface of `wg show all dump`, client names for admins only."""

from __future__ import annotations

import pytest

from backend.app.database import AsyncSessionLocal
from backend.app.models import WireGuardClient
from backend.app.services import wireguard

from .conftest import ClientFactory, create_user

DUMP = "\n".join(
    [
        "wg1\tPRIV1\tPUB1\t51821\toff",
        "wg1\tSITE\t(none)\t203.0.113.7:51821\t192.168.50.0/24\t1700000000\t10\t20\t25",
        "wg0\tPRIV0\tPUB0\t51820\toff",
        "wg0\tALICE\tPSK\t198.51.100.2:40000\t10.8.0.2/32,fd00::2/128\t1700000100\t1024\t2048\toff",
        "wg0\tGHOST\t(none)\t(none)\t10.8.0.3/32\t0\t0\t0\toff",
    ]
)


def fake_run(output: str):
    async def run(*args: str, stdin: str | None = None) -> str:
        assert args == ("wg", "show", "all", "dump")
        return output

    return run


def test_parse_dump_keeps_interfaces_apart_and_drops_secrets() -> None:
    interfaces = wireguard.parse_dump(DUMP)

    assert list(interfaces) == ["wg1", "wg0"]
    wg0 = interfaces["wg0"]
    assert (wg0["public_key"], wg0["listen_port"], wg0["managed"]) == ("PUB0", 51820, True)
    assert interfaces["wg1"]["managed"] is False
    alice, ghost = wg0["peers"]
    assert alice == {
        "public_key": "ALICE",
        "endpoint": "198.51.100.2:40000",
        "allowed_ips": "10.8.0.2/32, fd00::2/128",
        "latest_handshake": 1700000100,
        "transfer_rx": 1024,
        "transfer_tx": 2048,
    }
    assert ghost["endpoint"] is None and ghost["latest_handshake"] is None
    assert [p["public_key"] for p in interfaces["wg1"]["peers"]] == ["SITE"]
    assert "PRIV0" not in repr(interfaces) and "PSK" not in repr(interfaces)


async def test_status_lists_the_managed_interface_first(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wireguard, "_run", fake_run(DUMP))

    status = await wireguard.get_status()

    assert status["state"] == "running"
    assert [i["name"] for i in status["interfaces"]] == ["wg0", "wg1"]


async def test_status_when_the_managed_interface_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wireguard, "_run", fake_run(DUMP.split("\nwg0")[0]))

    status = await wireguard.get_status()

    assert status["state"] == "stopped"
    wg0, wg1 = status["interfaces"]
    assert (wg0["name"], wg0["running"], wg0["peers"]) == ("wg0", False, [])
    assert wg1["running"] is True


async def test_status_error(monkeypatch: pytest.MonkeyPatch) -> None:
    async def failing(*args: str, stdin: str | None = None) -> str:
        raise wireguard.WireGuardError("boom")

    monkeypatch.setattr(wireguard, "_run", failing)

    status = await wireguard.get_status()

    assert (status["state"], status["interfaces"]) == ("error", [])


async def _add_client(name: str, public_key: str) -> None:
    async with AsyncSessionLocal() as db:
        db.add(
            WireGuardClient(
                name=name,
                email=f"{name}@example.test",
                public_key=public_key,
                private_key="private",
                allocated_ips="10.8.0.2/32",
            )
        )
        await db.commit()


@pytest.mark.parametrize(("role", "expected"), [("admin", "alice"), ("user", None)])
async def test_client_names_and_addresses_are_shown_to_admins_only(
    monkeypatch: pytest.MonkeyPatch, api: ClientFactory, role: str, expected: str | None
) -> None:
    monkeypatch.setattr(wireguard, "_run", fake_run(DUMP))
    await _add_client("alice", "ALICE")
    await _add_client("site", "SITE")  # same key as a wg1 peer: not a client there
    await create_user("viewer", role=role)
    client = await api("viewer")

    response = await client.get("/api/status")

    assert response.status_code == 200, response.text
    wg0, wg1 = response.json()["interfaces"]
    assert [p["name"] for p in wg0["peers"]] == [expected, None]
    assert wg1["peers"][0]["name"] is None
    addresses = {
        p[field] for p in wg0["peers"] + wg1["peers"] for field in ("endpoint", "allowed_ips")
    }
    assert ("198.51.100.2:40000" in addresses) if role == "admin" else (addresses == {None})
    assert "PRIV" not in response.text and "PSK" not in response.text
