"""WireGuard runtime status router — accessible to all authenticated users."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import get_current_user
from ..config import GITHUB_REPOSITORY, app_settings
from ..database import get_db
from ..models import User, WireGuardClient
from ..schemas import AppVersionResponse, GithubReleaseResponse, WireGuardStatus
from ..services.github import fetch_latest_release
from ..services.wireguard import get_status

router = APIRouter()


@router.get("", response_model=WireGuardStatus)
async def wireguard_status(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Return current WireGuard state and peer statistics.

    Client names are listed under clients, an admin-only route: they are added
    to the peers of the managed interface for administrators only. The addresses of
    the peers (public endpoint, allowed IPs) are personal data: administrators only.
    """
    status = await get_status()
    if user.has_role("admin"):
        rows = await db.exec(select(WireGuardClient.public_key, WireGuardClient.name))
        names = dict(rows.all())
        for interface in status["interfaces"]:
            if interface["managed"]:
                for peer in interface["peers"]:
                    peer["name"] = names.get(peer["public_key"])
    else:
        for interface in status["interfaces"]:
            for peer in interface["peers"]:
                peer["endpoint"] = peer["allowed_ips"] = None
    return WireGuardStatus(**status)


@router.get("/version", response_model=AppVersionResponse)
async def app_version(_: Annotated[User, Depends(get_current_user)]):
    """Return application version loaded from APP_VERSION env var."""
    return AppVersionResponse(
        version=app_settings.app_version,
        repository=GITHUB_REPOSITORY,
        update_check_enabled=app_settings.update_check_enabled,
    )


@router.get("/latest-release", response_model=GithubReleaseResponse)
async def latest_release(_: Annotated[User, Depends(get_current_user)]):
    """Proxy GitHub releases API to avoid browser cross-origin/network restrictions."""
    return await fetch_latest_release()
