"""WireGuard server configuration stored in the database."""

from __future__ import annotations

from sqlmodel import delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..exceptions import NotFoundError, UnprocessableError
from ..models import WireGuardServer
from ..schemas import ServerCreate


async def get_server(db: AsyncSession) -> WireGuardServer:
    """Return the server configuration; NotFoundError when none is saved yet."""
    server = (await db.exec(select(WireGuardServer))).one_or_none()
    if not server:
        raise NotFoundError("Server not configured yet")
    return server


async def save_server(db: AsyncSession, data: ServerCreate) -> WireGuardServer:
    """Create the server configuration, or replace the saved one.

    The saved private key is never returned, so a blank one keeps it: only together
    with its own public key, or the clients would get one that does not match.
    """
    server = (await db.exec(select(WireGuardServer))).one_or_none()
    if data.private_key is None and (server is None or data.public_key != server.public_key):
        raise UnprocessableError("The private key of this public key is required")
    if server is None:
        server = WireGuardServer.model_validate(data)
    else:
        server.sqlmodel_update(
            data.model_dump(exclude={"private_key"} if data.private_key is None else None)
        )
    db.add(server)
    await db.commit()
    await db.refresh(server)
    return server


async def delete_server(db: AsyncSession) -> None:
    """Remove the saved server configuration."""
    await db.exec(delete(WireGuardServer))
    await db.commit()
