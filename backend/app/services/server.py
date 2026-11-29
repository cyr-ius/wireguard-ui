"""WireGuard server configuration stored in the database."""

from __future__ import annotations

from sqlmodel import delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..exceptions import NotFoundError
from ..models import WireGuardServer
from ..schemas import ServerCreate


async def get_server(db: AsyncSession) -> WireGuardServer:
    """Return the server configuration; NotFoundError when none is saved yet."""
    server = (await db.exec(select(WireGuardServer))).one_or_none()
    if not server:
        raise NotFoundError("Server not configured yet")
    return server


async def save_server(db: AsyncSession, data: ServerCreate) -> WireGuardServer:
    """Create the server configuration, or replace the saved one."""
    server = (await db.exec(select(WireGuardServer))).one_or_none()
    if server is None:
        server = WireGuardServer.model_validate(data)
    else:
        server.sqlmodel_update(data.model_dump())
    db.add(server)
    await db.commit()
    await db.refresh(server)
    return server


async def delete_server(db: AsyncSession) -> None:
    """Remove the saved server configuration."""
    await db.exec(delete(WireGuardServer))
    await db.commit()
