"""WireGuard runtime status router — accessible to all authenticated users."""

from typing import Annotated

from fastapi import APIRouter, Depends

from ..auth import get_current_user
from ..config import GITHUB_REPOSITORY, app_settings
from ..models import User
from ..schemas import AppVersionResponse, GithubReleaseResponse, WireGuardStatus
from ..services.github import fetch_latest_release
from ..services.wireguard import get_status

router = APIRouter()


@router.get("", response_model=WireGuardStatus)
async def wireguard_status(_: Annotated[User, Depends(get_current_user)]):
    """Return current WireGuard state and peer statistics."""
    return WireGuardStatus(**(await get_status()))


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
