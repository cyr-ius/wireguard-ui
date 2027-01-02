"""WireGuard clients router — full CRUD, admin only."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, status
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import get_current_admin
from ..database import get_db
from ..exceptions import BadRequestError
from ..models import User
from ..proxy import client_ip
from ..schemas import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    ClientConfigResponse,
    ClientCreate,
    ClientPage,
    ClientResponse,
    ClientUpdate,
    KeyPairResponse,
    SendClientEmailRequest,
    SuggestIpResponse,
)
from ..services import clients as clients_service
from ..services.audit import log_event
from ..services.email import send_client_config_email
from ..services.wireguard import generate_keypair, get_machine_ips

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("", response_model=ClientPage)
async def list_clients(
    _: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ClientPage:
    """Return a page of WireGuard clients ordered by name."""
    items, total, enabled = await clients_service.list_clients(db, limit=limit, offset=offset)
    return ClientPage(items=list(items), total=total, enabled=enabled)  # type: ignore[arg-type]


@router.post("", response_model=ClientResponse, status_code=status.HTTP_201_CREATED)
async def create_client(
    data: ClientCreate,
    background_tasks: BackgroundTasks,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ClientResponse:
    """Create a new WireGuard client peer and optionally send a config email."""
    client = await clients_service.create_client(db, data)
    emailed = False

    if data.send_email:
        # The client is created either way: a missing mail setup is only logged.
        try:
            email = await clients_service.prepare_config_email(db, client, data.email_language)
        except BadRequestError:
            logger.warning(
                "Email sending requested for client %r but SMTP is not configured.", client.name
            )
        else:
            emailed = True
            background_tasks.add_task(send_client_config_email, *email)
            logger.info("Scheduled config email for client %r to %r", client.name, client.email)

    await log_event(
        db,
        "client.created",
        actor=current_admin,
        target=f"client:{client.name}",
        details="config emailed" if emailed else None,
        ip_address=client_ip(request),
    )
    return client  # type: ignore[return-value]


@router.get("/suggest-ip", response_model=SuggestIpResponse)
async def suggest_ip(
    _: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SuggestIpResponse:
    """Return the next available IP address in the server network range."""
    return SuggestIpResponse(suggested_ip=await clients_service.suggest_ip(db))


@router.get("/utils/keypair", response_model=KeyPairResponse)
async def generate_client_keypair(
    _: Annotated[User, Depends(get_current_admin)],
) -> KeyPairResponse:
    """Generate a new WireGuard key pair for a client."""
    return KeyPairResponse(**(await generate_keypair()))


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
    return await clients_service.get_client(db, client_id)  # type: ignore[return-value]


@router.patch("/{client_id}", response_model=ClientResponse)
async def update_client(
    client_id: int,
    data: ClientUpdate,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ClientResponse:
    """Partially update a client's configuration."""
    client = await clients_service.update_client(db, client_id, data)
    await log_event(
        db,
        "client.updated",
        actor=current_admin,
        target=f"client:{client.name}",
        ip_address=client_ip(request),
    )
    return client  # type: ignore[return-value]


@router.delete("/{client_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_client(
    client_id: int,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Delete a client and remove its peer configuration."""
    name = await clients_service.delete_client(db, client_id)
    await log_event(
        db,
        "client.deleted",
        actor=current_admin,
        target=f"client:{name}",
        ip_address=client_ip(request),
    )


@router.get("/{client_id}/config", response_model=ClientConfigResponse)
async def get_client_config(
    client_id: int,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ClientConfigResponse:
    """Return the .conf content and QR code for a client."""
    config, qr_code_base64 = await clients_service.get_client_config(db, client_id)
    client = await clients_service.get_client(db, client_id)
    await log_event(
        db,
        "client.config_exported",
        actor=current_admin,
        target=f"client:{client.name}",
        ip_address=client_ip(request),
    )
    return ClientConfigResponse(client_id=client_id, config=config, qr_code_base64=qr_code_base64)


@router.post("/{client_id}/send-email", status_code=status.HTTP_204_NO_CONTENT)
async def send_client_email(
    client_id: int,
    body: SendClientEmailRequest,
    background_tasks: BackgroundTasks,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> None:
    """Schedule a WireGuard config email to the client in the requested language."""
    client = await clients_service.get_client(db, client_id)
    email = await clients_service.prepare_config_email(db, client, body.language)
    await log_event(
        db,
        "client.config_emailed",
        actor=current_admin,
        target=f"client:{client.name}",
        ip_address=client_ip(request),
    )
    background_tasks.add_task(send_client_config_email, *email)
    logger.info("Scheduled config email for client %r (language: %s)", client.name, email.language)
