"""Audit log: admin only, sorted, searched and filtered by the API."""

from __future__ import annotations

import datetime
import json
import socket
import ssl
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlmodel import select

from backend.app.config import app_settings
from backend.app.database import AsyncSessionLocal
from backend.app.models import AuditLog
from backend.app.security import MAX_BODY_BYTES
from backend.app.services import audit
from backend.app.services.audit import log_event

from .conftest import ClientFactory, set_password

pytestmark = pytest.mark.anyio


async def test_events_are_sorted_searched_and_filtered(api: ClientFactory) -> None:
    async with AsyncSessionLocal() as db:
        await log_event(db, "client.created", actor="alice", target="client:laptop_1")
        await log_event(db, "auth.login_failed", actor="mallory", success=False)
        await log_event(db, "client.deleted", actor="alice", target="client:phone")
    await set_password(app_settings.admin_username)
    admin = await api(app_settings.admin_username)

    async def actions(**params: str) -> list[str]:
        page = (await admin.get("/api/audit", params=params)).json()
        return [event["action"] for event in page["items"] if event["action"] != "auth.login"]

    assert await actions() == ["client.deleted", "auth.login_failed", "client.created"]
    assert await actions(sort="action", order="asc") == [
        "auth.login_failed",
        "client.created",
        "client.deleted",
    ]
    assert await actions(search="mallory") == ["auth.login_failed"]
    assert await actions(search="laptop_1") == ["client.created"]
    assert await actions(success="false") == ["auth.login_failed"]
    assert await actions(action="client.deleted") == ["client.deleted"]
    assert (await admin.get("/api/audit", params={"sort": "details"})).status_code == 422


async def test_an_anonymous_login_cannot_fill_the_audit_log(api: ClientFactory) -> None:
    client = await api()

    async def chunks():
        # No Content-Length: the size is only known by counting what arrives.
        for _ in range(3):
            yield b"u" * (MAX_BODY_BYTES // 2)

    long_json = await client.post("/api/auth/login", json={"username": "u" * 256, "password": "x"})
    long_form = await client.post("/api/auth/token", data={"username": "u" * 5000, "password": "x"})
    too_large = [
        await client.post("/api/auth/login", content=chunks()),
        await client.post(
            "/api/auth/token",
            content=chunks(),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        ),
    ]

    assert (long_json.status_code, long_form.status_code) == (422, 401)
    assert [r.status_code for r in too_large] == [413, 413]
    async with AsyncSessionLocal() as db:
        actors = (await db.exec(select(AuditLog.actor_username))).all()
    assert actors == ["u" * 255]


@pytest.fixture
def syslog_server(monkeypatch: pytest.MonkeyPatch) -> Iterator[socket.socket]:
    """A UDP syslog server on localhost, set as AUDIT_SYSLOG_HOST."""
    server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server.bind(("127.0.0.1", 0))
    server.settimeout(5)
    monkeypatch.setattr(app_settings, "audit_syslog_host", "127.0.0.1")
    monkeypatch.setattr(app_settings, "audit_syslog_port", server.getsockname()[1])
    audit._syslog_logger.cache_clear()
    yield server
    audit._syslog_logger.cache_clear()
    server.close()


async def test_events_are_copied_to_syslog_as_one_json_line(
    syslog_server: socket.socket,
) -> None:
    async with AsyncSessionLocal() as db:
        await log_event(db, "auth.login_failed", actor="mallory", target="x\nforged", success=False)

    message = syslog_server.recv(4096).decode().rstrip("\x00")

    # <36> = facility auth (4) * 8 + severity warning (4): a failure.
    assert message.startswith("<36>wireguard-ui: ")
    event = json.loads(message.split(": ", 1)[1])
    assert (event["action"], event["actor"], event["success"]) == (
        "auth.login_failed",
        "mallory",
        False,
    )
    assert "\n" not in message  # a line break in a field cannot forge a syslog line


def _self_signed_localhost(directory: Path) -> tuple[Path, Path]:
    """Write a certificate and key for "localhost", signed by themselves."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=1))
        .not_valid_after(now + datetime.timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    cert_file, key_file = directory / "cert.pem", directory / "key.pem"
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return cert_file, key_file


@pytest.mark.parametrize("trusted", [True, False], ids=["trusted CA", "unknown CA"])
async def test_events_go_over_tls_only_to_a_verified_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, trusted: bool
) -> None:
    cert_file, key_file = _self_signed_localhost(tmp_path)
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(cert_file, key_file)
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(5)
    received: list[bytes] = []

    def serve() -> None:
        try:
            conn, _ = listener.accept()
            with server_context.wrap_socket(conn, server_side=True) as tls:
                tls.settimeout(5)
                received.append(tls.recv(4096))
        except OSError, ssl.SSLError:
            pass  # the client refused the certificate

    thread = threading.Thread(target=serve)
    thread.start()
    monkeypatch.setattr(app_settings, "audit_syslog_host", "localhost")
    monkeypatch.setattr(app_settings, "audit_syslog_port", listener.getsockname()[1])
    monkeypatch.setattr(app_settings, "audit_syslog_protocol", "tls")
    monkeypatch.setattr(app_settings, "audit_syslog_ca_file", cert_file if trusted else None)
    audit._syslog_logger.cache_clear()
    try:
        async with AsyncSessionLocal() as db:
            await log_event(db, "auth.login", actor="alice")
        thread.join(10)
    finally:
        audit._syslog_logger.cache_clear()
        listener.close()

    if trusted:
        length, frame = received[0].split(b" ", 1)
        # RFC 5425 octet counting; <38> = facility auth (4) * 8 + severity info (6).
        assert int(length) == len(frame) and frame.startswith(b"<38>wireguard-ui: ")
        assert json.loads(frame.split(b": ", 1)[1])["action"] == "auth.login"
    else:
        assert received in ([], [b""])
