"""WireGuard server configuration and service control router."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlmodel import delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import get_current_admin
from ..database import get_db
from ..models import User, WireGuardServer
from ..schemas import KeyPairResponse, ServerCreate, ServerResponse
from ..services.audit import log_event
from ..services.wireguard import (
    WireGuardError,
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
    server = (await db.exec(select(WireGuardServer))).one_or_none()
    if not server:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Server not configured yet")
    return server


@router.put("", response_model=ServerResponse)
async def upsert_server(
    data: ServerCreate,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Create or replace the WireGuard server configuration."""
    server = (await db.exec(select(WireGuardServer))).one_or_none()

    if server is None:
        server = WireGuardServer.model_validate(data)
        db.add(server)
    else:
        server.sqlmodel_update(data.model_dump())
        db.add(server)
    await db.commit()
    await db.refresh(server)

    try:
        await write_server_config()
    except WireGuardError as exc:
        logger.exception("WireGuard apply config failed: %s", exc)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to apply WireGuard configuration. Check server logs.",
        ) from exc
    except Exception as exc:
        logger.exception("Unexpected error while applying WireGuard config: %s", exc)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to apply WireGuard configuration. Check server logs.",
        ) from exc

    await log_event(db, "server.updated", actor=current_admin, request=request)
    return server


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def reset_server(
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Remove the saved WireGuard server configuration."""
    await db.exec(delete(WireGuardServer))
    await db.commit()
    await log_event(db, "server.reset", actor=current_admin, request=request)


@router.post("/keypair", response_model=KeyPairResponse)
async def gen_keypair(_: Annotated[User, Depends(get_current_admin)]):
    """Generate and return a new WireGuard key pair."""
    try:
        return KeyPairResponse(**(await generate_keypair()))
    except WireGuardError as exc:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


@router.post("/apply", status_code=status.HTTP_204_NO_CONTENT)
async def apply_config(
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Write config to disk and restart WireGuard."""
    try:
        await write_server_config()
        await restart_service()
    except WireGuardError as exc:
        logger.exception("WireGuard apply config failed: %s", exc)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to apply WireGuard configuration. Check server logs.",
        ) from exc
    except Exception as exc:
        logger.exception("Unexpected error while applying WireGuard config: %s", exc)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to apply WireGuard configuration. Check server logs.",
        ) from exc
    await log_event(db, "server.apply", actor=current_admin, request=request)


@router.post("/service/{action}", status_code=status.HTTP_204_NO_CONTENT)
async def control_service(
    action: str,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """start | stop | restart the WireGuard interface."""
    try:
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
    except WireGuardError as exc:
        logger.exception("WireGuard service action '%s' failed: %s", action, exc)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="WireGuard service action failed. Check server logs.",
        ) from exc
    await log_event(db, f"server.service.{action}", actor=current_admin, request=request)
