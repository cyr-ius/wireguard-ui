"""WireGuard clients router — full CRUD, admin only."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import get_current_admin
from ..database import get_db
from ..models import (
    GlobalSettings,
    SmtpSettings,
    User,
    WireGuardClient,
    WireGuardServer,
)
from ..schemas import (
    ClientConfigResponse,
    ClientCreate,
    ClientResponse,
    ClientUpdate,
    KeyPairResponse,
    SendClientEmailRequest,
    SuggestIpResponse,
)
from ..services.audit import log_event
from ..services.email import SupportedLanguage, send_client_config_email
from ..services.ip_suggestion import suggest_next_ip
from ..services.qr import generate_qr_code_base64
from ..services.wireguard import (
    WireGuardError,
    build_client_config,
    generate_keypair,
    get_machine_ips,
    reload_peers,
    write_server_config,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("", response_model=list[ClientResponse])
async def list_clients(
    _: Annotated[User, Depends(get_current_admin)], db: Annotated[AsyncSession, Depends(get_db)]
) -> list[ClientResponse]:
    """List all WireGuard clients ordered by name."""
    result = await db.exec(select(WireGuardClient).order_by(WireGuardClient.name))
    return result.all()  # type: ignore[return-value]


@router.post("", response_model=ClientResponse, status_code=status.HTTP_201_CREATED)
async def create_client(
    data: ClientCreate,
    background_tasks: BackgroundTasks,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ClientResponse:
    """Create a new WireGuard client peer and optionally send a config email."""

    # Uniqueness checks
    for field, value, msg in [
        (WireGuardClient.name, data.name, "Client name already in use"),
        (WireGuardClient.email, data.email, "Email address already in use"),
        (
            WireGuardClient.allocated_ips,
            data.allocated_ips,
            "IP address already in use",
        ),
    ]:
        if (await db.exec(select(WireGuardClient).where(field == value))).one_or_none():
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=msg)

    try:
        keys = await generate_keypair()
    except WireGuardError as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

    payload = data.model_dump(exclude={"send_email", "email_language"})
    payload["public_key"] = keys["public_key"]
    payload["private_key"] = keys["private_key"]
    payload["preshared_key"] = payload.get("preshared_key") or ""

    client = WireGuardClient.model_validate(payload)
    db.add(client)
    await db.commit()
    await db.refresh(client)

    if client.enabled:
        try:
            await write_server_config()
            await reload_peers()
        except WireGuardError as exc:
            raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

    # Optionally send configuration email in background
    if data.send_email:
        server = (await db.exec(select(WireGuardServer))).one_or_none()
        settings = (await db.exec(select(GlobalSettings))).one_or_none()
        smtp = (await db.exec(select(SmtpSettings))).one_or_none()

        if server and settings and smtp and smtp.server:
            config_content = build_client_config(client, server, settings)
            default_language = (
                smtp.default_language if smtp.default_language in ("en", "fr", "es") else "en"
            )
            lang: SupportedLanguage = (
                data.email_language
                if data.email_language in ("en", "fr", "es")
                else default_language
            )  # type: ignore[assignment]

            background_tasks.add_task(
                send_client_config_email,
                client,
                server,
                settings,
                smtp,
                config_content,
                lang,
            )
            logger.info(
                "Scheduled config email for client '%s' to %s",
                client.name,
                client.email,
            )
        else:
            logger.warning(
                "Email sending requested for client '%s' but SMTP is not configured.",
                client.name,
            )

    await log_event(
        db,
        "client.created",
        actor=current_admin,
        target=f"client:{client.name}",
        request=request,
    )
    return client  # type: ignore[return-value]


@router.get("/suggest-ip", response_model=SuggestIpResponse)
async def suggest_ip(
    _: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SuggestIpResponse:
    """Return the next available IP address in the server network range."""
    server = (await db.exec(select(WireGuardServer))).one_or_none()
    if not server:
        return SuggestIpResponse(suggested_ip=None)

    # Collect all currently allocated IPs
    clients = (await db.exec(select(WireGuardClient))).all()
    allocated = [c.allocated_ips for c in clients]

    suggested = suggest_next_ip(server.address, allocated)
    return SuggestIpResponse(suggested_ip=suggested)


@router.get("/utils/keypair", response_model=KeyPairResponse)
async def generate_client_keypair(
    _: Annotated[User, Depends(get_current_admin)],
) -> KeyPairResponse:
    """Generate a new WireGuard key pair for a client."""
    try:
        return KeyPairResponse(**(await generate_keypair()))
    except WireGuardError as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


@router.get("/utils/machine-ips")
async def machine_ips(_: Annotated[User, Depends(get_current_admin)]) -> list[dict]:
    """Return all non-loopback IP addresses on the host machine."""
    return get_machine_ips()


@router.get("/{client_id}", response_model=ClientResponse)
async def get_client(
    client_id: int,
    _: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ClientResponse:
    """Retrieve a single client by ID."""
    c = await db.get(WireGuardClient, client_id)
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Client not found")
    return c  # type: ignore[return-value]


@router.patch("/{client_id}", response_model=ClientResponse)
async def update_client(
    client_id: int,
    data: ClientUpdate,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ClientResponse:
    """Partially update a client's configuration."""
    c = await db.get(WireGuardClient, client_id)
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Client not found")

    payload = data.model_dump(exclude_unset=True)
    unique_checks = [
        ("name", WireGuardClient.name, "Client name already in use"),
        ("email", WireGuardClient.email, "Email address already in use"),
        ("allocated_ips", WireGuardClient.allocated_ips, "IP address already in use"),
    ]
    for field_name, model_field, message in unique_checks:
        if field_name not in payload:
            continue
        if payload[field_name] == getattr(c, field_name):
            continue
        existing = (
            await db.exec(select(WireGuardClient).where(model_field == payload[field_name]))
        ).one_or_none()
        if existing:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=message)

    c.sqlmodel_update(payload)
    db.add(c)
    await db.commit()
    await db.refresh(c)

    try:
        await write_server_config()
        await reload_peers()
    except WireGuardError as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

    await log_event(
        db,
        "client.updated",
        actor=current_admin,
        target=f"client:{c.name}",
        request=request,
    )
    return c  # type: ignore[return-value]


@router.delete("/{client_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_client(
    client_id: int,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Delete a client and remove its peer configuration."""
    c = await db.get(WireGuardClient, client_id)
    if not c:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Client not found")
    client_name = c.name
    await db.delete(c)
    await db.commit()

    try:
        await write_server_config()
        await reload_peers()
    except WireGuardError as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc

    await log_event(
        db,
        "client.deleted",
        actor=current_admin,
        target=f"client:{client_name}",
        request=request,
    )


@router.get("/{client_id}/config", response_model=ClientConfigResponse)
async def get_client_config(
    client_id: int,
    _: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ClientConfigResponse:
    """Return the .conf content and QR code for a client."""
    client = await db.get(WireGuardClient, client_id)
    server = (await db.exec(select(WireGuardServer))).one_or_none()
    settings = (await db.exec(select(GlobalSettings))).one_or_none()

    if not client:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Client not found")
    if not server:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Server not configured")
    if not settings:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Settings not configured")

    config_content = build_client_config(client, server, settings)
    qr_code_base64 = generate_qr_code_base64(config_content)

    return ClientConfigResponse(
        client_id=client_id,
        config=config_content,
        qr_code_base64=qr_code_base64,
    )


@router.post("/{client_id}/send-email", status_code=status.HTTP_204_NO_CONTENT)
async def send_client_email(
    client_id: int,
    body: SendClientEmailRequest,
    background_tasks: BackgroundTasks,
    _: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Schedule a WireGuard config email to the client in the requested language."""
    client = await db.get(WireGuardClient, client_id)
    if not client:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Client not found")

    server = (await db.exec(select(WireGuardServer))).one_or_none()
    settings = (await db.exec(select(GlobalSettings))).one_or_none()
    smtp = (await db.exec(select(SmtpSettings))).one_or_none()

    if not server:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Server not configured")
    if not settings:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Settings not configured")
    if not smtp or not smtp.server or not smtp.port:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="SMTP is not configured. Please configure it in Administration > Mail Server.",
        )

    config_content = build_client_config(client, server, settings)
    default_language = (
        smtp.default_language if smtp.default_language in ("en", "fr", "es") else "en"
    )
    lang: SupportedLanguage = (
        body.language if body.language in ("en", "fr", "es") else default_language
    )  # type: ignore[assignment]

    background_tasks.add_task(
        send_client_config_email,
        client,
        server,
        settings,
        smtp,
        config_content,
        lang,
    )

    logger.info(
        "Scheduled config email for client '%s' (language: %s)",
        client.name,
        lang,
    )
