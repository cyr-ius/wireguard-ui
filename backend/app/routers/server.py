"""WireGuard server configuration and service control router."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import get_current_admin
from ..database import get_db
from ..models import User
from ..proxy import client_ip
from ..schemas import KeyPairResponse, ServerCreate, ServerResponse
from ..services import server as server_service
from ..services.audit import log_event
from ..services.wireguard import (
    generate_keypair,
    restart_service,
    start_service,
    stop_service,
    write_server_config,
)

router = APIRouter()
logger = logging.getLogger(__name__)


@router.get("", response_model=ServerResponse)
async def get_server(
    _: Annotated[User, Depends(get_current_admin)], db: Annotated[AsyncSession, Depends(get_db)]
):
    """Return the saved WireGuard server configuration."""
    return await server_service.get_server(db)


@router.put("", response_model=ServerResponse)
async def upsert_server(
    data: ServerCreate,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Create or replace the WireGuard server configuration."""
    server = await server_service.save_server(db, data)
    await write_server_config()

    await log_event(db, "server.updated", actor=current_admin, ip_address=client_ip(request))
    return server


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def reset_server(
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Remove the saved WireGuard server configuration."""
    await server_service.delete_server(db)
    await log_event(db, "server.reset", actor=current_admin, ip_address=client_ip(request))


@router.post("/keypair", response_model=KeyPairResponse)
async def gen_keypair(_: Annotated[User, Depends(get_current_admin)]):
    """Generate and return a new WireGuard key pair."""
    return KeyPairResponse(**(await generate_keypair()))


@router.post("/apply", status_code=status.HTTP_204_NO_CONTENT)
async def apply_config(
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Write config to disk and restart WireGuard."""
    await write_server_config()
    await restart_service()
    await log_event(db, "server.apply", actor=current_admin, ip_address=client_ip(request))


@router.post("/service/{action}", status_code=status.HTTP_204_NO_CONTENT)
async def control_service(
    action: str,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """start | stop | restart the WireGuard interface."""
    match action:
        case "start":
            await write_server_config()
            await start_service()
        case "stop":
            await stop_service()
        case "restart":
            await write_server_config()
            await restart_service()
        case _:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"Unknown action: {action}")
    await log_event(
        db, f"server.service.{action}", actor=current_admin, ip_address=client_ip(request)
    )
