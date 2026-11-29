"""Global settings CRUD helpers."""

from __future__ import annotations

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..models import GlobalSettings

SETTINGS_DEFAULTS: dict = {
    "endpoint_address": None,
    "dns_servers": ["1.1.1.1"],
    "mtu": None,
    "persistent_keepalive": None,
    "maintenance_mode": False,
}


async def get_or_create_settings(db: AsyncSession) -> GlobalSettings:
    """Return the single GlobalSettings row, creating it with defaults if absent."""
    settings = (await db.exec(select(GlobalSettings))).one_or_none()
    if settings is None:
        settings = GlobalSettings.model_validate(SETTINGS_DEFAULTS)
        db.add(settings)
        await db.commit()
        await db.refresh(settings)
    return settings


async def update_settings(db: AsyncSession, values: dict) -> GlobalSettings:
    """Apply ``values`` to the global settings and return them."""
    settings = await get_or_create_settings(db)
    settings.sqlmodel_update(values)
    db.add(settings)
    await db.commit()
    await db.refresh(settings)
    return settings


async def reset_settings(db: AsyncSession) -> GlobalSettings:
    """Put the global network settings back to their defaults."""
    return await update_settings(db, SETTINGS_DEFAULTS)
