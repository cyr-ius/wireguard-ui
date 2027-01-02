"""WireGuard clients: CRUD, configuration file and configuration email."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, NamedTuple, cast

from sqlmodel import func, select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..exceptions import BadRequestError, NotFoundError, UnprocessableError
from ..models import GlobalSettings, SmtpSettings, WireGuardClient, WireGuardServer
from ..schemas import ClientCreate, ClientUpdate
from .email import SupportedLanguage
from .ip_suggestion import suggest_next_ip
from .qr import generate_qr_code_base64
from .smtp import get_effective_smtp_settings
from .wireguard import (
    build_client_config,
    generate_keypair,
    generate_preshared_key,
    reload_peers,
    write_server_config,
)

EMAIL_LANGUAGES: tuple[SupportedLanguage, ...] = ("en", "fr", "es")

# Columns that no two clients may share, with the error returned on a duplicate.
_UNIQUE_FIELDS: tuple[tuple[str, Any, str], ...] = (
    ("name", WireGuardClient.name, "Client name already in use"),
    ("email", WireGuardClient.email, "Email address already in use"),
    ("allocated_ips", WireGuardClient.allocated_ips, "IP address already in use"),
)


class ConfigEmail(NamedTuple):
    """Arguments of ``send_client_config_email``, in its order."""

    client: WireGuardClient
    server: WireGuardServer
    settings: GlobalSettings
    smtp: SmtpSettings
    config: str
    language: SupportedLanguage


async def _apply_peers() -> None:
    """Write the server configuration and load the peers into the running interface."""
    await write_server_config()
    await reload_peers()


async def _ensure_unique(
    db: AsyncSession, values: dict[str, Any], current: WireGuardClient | None = None
) -> None:
    """Raise UnprocessableError when a unique value of ``values`` belongs to another client."""
    for field_name, column, message in _UNIQUE_FIELDS:
        if field_name not in values:
            continue
        if current is not None and values[field_name] == getattr(current, field_name):
            continue
        if (await db.exec(select(WireGuardClient).where(column == values[field_name]))).first():
            raise UnprocessableError(message)


async def _server_and_settings(db: AsyncSession) -> tuple[WireGuardServer, GlobalSettings]:
    """Return the server and the global settings; BadRequestError when one is missing."""
    server = (await db.exec(select(WireGuardServer))).one_or_none()
    settings = (await db.exec(select(GlobalSettings))).one_or_none()
    if not server:
        raise BadRequestError("Server not configured")
    if not settings:
        raise BadRequestError("Settings not configured")
    return server, settings


async def list_clients(
    db: AsyncSession, *, limit: int, offset: int
) -> tuple[Sequence[WireGuardClient], int, int]:
    """Return a page of clients ordered by name, the total count and the enabled count."""
    count = select(func.count()).select_from(WireGuardClient)
    total = (await db.exec(count)).one()
    enabled = (await db.exec(count.where(WireGuardClient.enabled == True))).one()  # noqa: E712
    query = select(WireGuardClient).order_by(WireGuardClient.name).offset(offset).limit(limit)
    return (await db.exec(query)).all(), total, enabled


async def get_client(db: AsyncSession, client_id: int) -> WireGuardClient:
    """Return client ``client_id``; NotFoundError when it does not exist."""
    client = await db.get(WireGuardClient, client_id)
    if not client:
        raise NotFoundError("Client not found")
    return client


async def create_client(db: AsyncSession, data: ClientCreate) -> WireGuardClient:
    """Create a client with new keys, and load it into WireGuard when enabled.

    A preshared key is generated unless one is given or generation is turned off.
    """
    payload = data.model_dump(exclude={"send_email", "email_language", "generate_preshared_key"})
    await _ensure_unique(db, payload)

    keys = await generate_keypair()
    payload["public_key"] = keys["public_key"]
    payload["private_key"] = keys["private_key"]
    preshared_key = payload.get("preshared_key") or ""
    if not preshared_key and data.generate_preshared_key:
        preshared_key = await generate_preshared_key()
    payload["preshared_key"] = preshared_key

    client = WireGuardClient.model_validate(payload)
    db.add(client)
    await db.commit()
    await db.refresh(client)

    if client.enabled:
        await _apply_peers()
    return client


async def update_client(db: AsyncSession, client_id: int, data: ClientUpdate) -> WireGuardClient:
    """Apply the fields set in ``data`` to client ``client_id`` and reload the peers."""
    client = await get_client(db, client_id)
    payload = data.model_dump(exclude_unset=True)
    await _ensure_unique(db, payload, current=client)

    client.sqlmodel_update(payload)
    db.add(client)
    await db.commit()
    await db.refresh(client)

    await _apply_peers()
    return client


async def delete_client(db: AsyncSession, client_id: int) -> str:
    """Delete client ``client_id``, reload the peers and return the client's name."""
    client = await get_client(db, client_id)
    name = client.name
    await db.delete(client)
    await db.commit()

    await _apply_peers()
    return name


async def suggest_ip(db: AsyncSession) -> str | None:
    """Return the next free address of the server network, or None without a server."""
    server = (await db.exec(select(WireGuardServer))).one_or_none()
    if not server:
        return None
    allocated = [c.allocated_ips for c in (await db.exec(select(WireGuardClient))).all()]
    return suggest_next_ip(server.address, allocated)


async def get_client_config(db: AsyncSession, client_id: int) -> tuple[str, str]:
    """Return the ``.conf`` content of client ``client_id`` and its QR code in base64."""
    client = await get_client(db, client_id)
    server, settings = await _server_and_settings(db)
    config = build_client_config(client, server, settings)
    return config, generate_qr_code_base64(config)


async def prepare_config_email(
    db: AsyncSession, client: WireGuardClient, language: str
) -> ConfigEmail:
    """Return what is needed to email ``client`` its configuration.

    An unsupported ``language`` falls back to the default language of the SMTP
    settings. Raises BadRequestError when the server, the settings or SMTP are not
    configured.
    """
    server, settings = await _server_and_settings(db)
    smtp = await get_effective_smtp_settings(db)
    if not smtp.server or not smtp.port:
        raise BadRequestError(
            "SMTP is not configured. Please configure it in Administration > Mail Server."
        )

    default = smtp.default_language if smtp.default_language in EMAIL_LANGUAGES else "en"
    chosen = language if language in EMAIL_LANGUAGES else default
    return ConfigEmail(
        client=client,
        server=server,
        settings=settings,
        smtp=smtp,
        config=build_client_config(client, server, settings),
        language=cast(SupportedLanguage, chosen),
    )
