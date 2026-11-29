"""User management router — admin only."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import get_current_admin
from ..database import get_db
from ..models import User
from ..proxy import client_ip
from ..schemas import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    RoleResponse,
    UserCreate,
    UserPage,
    UserResponse,
    UserUpdate,
)
from ..services import users as users_service
from ..services.audit import log_event

router = APIRouter()


@router.get("", response_model=UserPage)
async def list_users(
    _: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> UserPage:
    """Return a page of users ordered by username."""
    items, total = await users_service.list_users(db, limit=limit, offset=offset)
    return UserPage(items=list(items), total=total)  # type: ignore[arg-type]


@router.get("/utils/roles", response_model=list[RoleResponse])
async def list_roles(
    _: Annotated[User, Depends(get_current_admin)], db: Annotated[AsyncSession, Depends(get_db)]
):
    """Return all available roles."""
    return await users_service.list_roles(db)


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def create_user(
    data: UserCreate,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Create a new user with hashed password and assigned roles."""
    created = await users_service.create_user(db, data)
    await log_event(
        db,
        "user.created",
        actor=current_admin,
        target=f"user:{created.username}",
        ip_address=client_ip(request),
    )
    return created


@router.get("/{user_id}", response_model=UserResponse)
async def get_user(
    user_id: int,
    _: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Return a single user by ID."""
    return await users_service.get_user(db, user_id)


@router.patch("/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: int,
    data: UserUpdate,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Partially update a user's profile and roles."""
    user = await users_service.update_user(db, user_id, data, current_admin)
    await log_event(
        db,
        "user.updated",
        actor=current_admin,
        target=f"user:{user.username}",
        ip_address=client_ip(request),
    )
    return user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: int,
    request: Request,
    current_admin: Annotated[User, Depends(get_current_admin)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Delete a user, preventing self-deletion and removal of the last admin."""
    username = await users_service.delete_user(db, user_id, current_admin)
    await log_event(
        db,
        "user.deleted",
        actor=current_admin,
        target=f"user:{username}",
        ip_address=client_ip(request),
    )
