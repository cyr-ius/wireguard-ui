"""Personal Access Token generation, hashing and validation."""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import selectinload
from sqlmodel import delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..config import app_settings
from ..exceptions import NotFoundError
from ..models import PersonalAccessToken, User, utc_now

TOKEN_PREFIX = "wgui_pat_"

_DURATION_TO_DELTA: dict[str, timedelta | None] = {
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
    "90d": timedelta(days=90),
    "1y": timedelta(days=365),
    "unlimited": None,
}


def hash_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest of a raw PAT (tokens are high-entropy, no salt needed)."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def expires_at_for(duration: str) -> datetime | None:
    """Return the expiry datetime for a duration code, or None for 'unlimited'."""
    delta = _DURATION_TO_DELTA.get(duration)
    return utc_now() + delta if delta is not None else None


def generate_raw_token() -> tuple[str, str]:
    """Return a (raw_token, token_prefix) pair. The raw token is shown once, never stored."""
    secret = secrets.token_urlsafe(32)
    raw_token = f"{TOKEN_PREFIX}{secret}"
    return raw_token, raw_token[: len(TOKEN_PREFIX) + 8]


async def resolve_user_from_pat(db: AsyncSession, raw_token: str) -> User | None:
    """Return the active User owning a valid, non-expired, non-revoked PAT.

    No token is accepted while API_KEYS_ENABLED is false, already issued ones included.
    """
    if not app_settings.api_keys_enabled or not raw_token.startswith(TOKEN_PREFIX):
        return None

    token_hash = hash_token(raw_token)
    pat = (
        await db.exec(
            select(PersonalAccessToken).where(PersonalAccessToken.token_hash == token_hash)
        )
    ).one_or_none()
    if pat is None or pat.revoked:
        return None
    if pat.expires_at is not None:
        # SQLite round-trips datetimes as naive; assume UTC (as stored) before comparing.
        expires_at = (
            pat.expires_at.replace(tzinfo=UTC) if pat.expires_at.tzinfo is None else pat.expires_at
        )
        if expires_at < utc_now():
            return None

    user = (
        await db.exec(
            select(User).where(User.id == pat.user_id).options(selectinload(User.roles))  # type: ignore[arg-type]
        )
    ).one_or_none()
    if user is None or not user.active:
        return None

    pat.last_used_at = utc_now()
    db.add(pat)
    await db.commit()

    return user


async def list_tokens(db: AsyncSession, user_id: int) -> Sequence[PersonalAccessToken]:
    """Return the tokens of ``user_id``, most recent first."""
    result = await db.exec(
        select(PersonalAccessToken)
        .where(PersonalAccessToken.user_id == user_id)
        .order_by(PersonalAccessToken.created_at.desc())  # type: ignore[attr-defined]
    )
    return result.all()


async def create_token(
    db: AsyncSession, user_id: int, name: str, duration: str
) -> tuple[str, PersonalAccessToken]:
    """Create a token for ``user_id``; return its raw value, shown only once, and the row."""
    raw_token, prefix = generate_raw_token()
    pat = PersonalAccessToken(
        user_id=user_id,
        name=name,
        token_prefix=prefix,
        token_hash=hash_token(raw_token),
        expires_at=expires_at_for(duration),
    )
    db.add(pat)
    await db.commit()
    await db.refresh(pat)
    return raw_token, pat


async def delete_tokens(db: AsyncSession, user_id: int) -> None:
    """Delete every token of ``user_id``, in the transaction of the caller (no commit)."""
    await db.exec(delete(PersonalAccessToken).where(PersonalAccessToken.user_id == user_id))


async def revoke_token(db: AsyncSession, user_id: int, token_id: int) -> str:
    """Delete token ``token_id`` of ``user_id`` and return its name.

    A token of another user is reported as not found: a user only sees and
    revokes their own tokens.
    """
    pat = (
        await db.exec(
            select(PersonalAccessToken).where(
                PersonalAccessToken.id == token_id,
                PersonalAccessToken.user_id == user_id,
            )
        )
    ).one_or_none()
    if not pat:
        raise NotFoundError("Token not found")
    name = pat.name
    await db.delete(pat)
    await db.commit()
    return name
