"""User management: accounts, roles and the last-administrator guard."""

from collections.abc import Sequence

from anyio import to_thread
from sqlalchemy.orm import selectinload
from sqlmodel import func, select
from sqlmodel.ext.asyncio.session import AsyncSession
from sqlmodel.sql.expression import SelectOfScalar

from ..exceptions import BadRequestError, NotFoundError, UnprocessableError
from ..models import Role, User
from ..schemas import UserCreate, UserListQuery, UserUpdate
from .listing import contains_text, sorted_by
from .passwords import hash_password
from .pat import delete_tokens


async def load_roles(db: AsyncSession, role_ids: list[int]) -> list[Role]:
    """Load Role objects by ID list, raising 400 if the list is empty."""
    if not role_ids:
        raise BadRequestError("Role is required")

    result = await db.exec(select(Role).where(Role.id.in_(role_ids)))
    roles = result.all()
    role_by_id = {r.id: r for r in roles if r.id is not None}
    return [role_by_id[rid] for rid in role_ids if rid in role_by_id]


async def count_active_admins(db: AsyncSession) -> int:
    """Return the number of active users holding the 'admin' role."""
    result = await db.exec(
        select(User).options(selectinload(User.roles))  # type: ignore[arg-type]
    )
    return sum(1 for u in result.all() if u.active and u.has_role("admin"))


async def ensure_not_last_active_admin(db: AsyncSession, user: User) -> None:
    """Raise 400 if ``user`` is the only remaining active administrator.

    Guards against locking every admin out of the application: called before
    deleting a user, deactivating one, or stripping their admin role.
    """
    if not user.active or not user.has_role("admin"):
        return
    if await count_active_admins(db) <= 1:
        raise BadRequestError("Cannot remove, deactivate or demote the last active administrator")


def _with_roles(query: SelectOfScalar[User]) -> SelectOfScalar[User]:
    """Return ``query`` with the roles of the users loaded eagerly."""
    return query.options(selectinload(User.roles))  # type: ignore[arg-type]


async def list_users(db: AsyncSession, query: UserListQuery) -> tuple[Sequence[User], int]:
    """Return a page of users with their roles and the count of the matching users."""
    conditions = []
    if query.search:
        conditions.append(
            contains_text(
                [User.username, User.email, User.first_name, User.last_name], query.search
            )
        )
    if query.active is not None:
        conditions.append(User.active == query.active)
    if query.role:
        conditions.append(User.roles.any(Role.name == query.role))  # type: ignore[attr-defined]

    total = (await db.exec(select(func.count()).select_from(User).where(*conditions))).one()
    page = sorted_by(
        _with_roles(select(User).where(*conditions)),
        getattr(User, query.sort),
        query.order,
        User.id,
    )
    return (await db.exec(page.offset(query.offset).limit(query.limit))).all(), total


async def list_roles(db: AsyncSession) -> Sequence[Role]:
    """Return every role, ordered by name."""
    return (await db.exec(select(Role).order_by(Role.name))).all()


async def get_user(db: AsyncSession, user_id: int) -> User:
    """Return user ``user_id`` with their roles; NotFoundError when it does not exist."""
    user = (await db.exec(_with_roles(select(User).where(User.id == user_id)))).one_or_none()
    if not user:
        raise NotFoundError("User not found")
    return user


async def create_user(db: AsyncSession, data: UserCreate) -> User:
    """Create a local user; the password chosen by the administrator must be changed."""
    for field, value, message in [
        (User.username, data.username, "Username already in use"),
        (User.email, data.email, "Email already in use"),
    ]:
        if (await db.exec(select(User).where(field == value))).one_or_none():
            raise UnprocessableError(message)

    payload = data.model_dump(exclude={"password", "role_ids"})
    payload["hashed_password"] = await to_thread.run_sync(hash_password, data.password)
    # The administrator chose this password: the user replaces it at first login.
    payload["must_change_password"] = True
    user = User.model_validate(payload)
    user.roles = await load_roles(db, data.role_ids)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return await get_user(db, user.id)  # type: ignore[arg-type]


async def update_user(db: AsyncSession, user_id: int, data: UserUpdate, actor: User) -> User:
    """Apply the fields set in ``data`` to user ``user_id``, changed by ``actor``.

    The identity of an externally managed account belongs to its provider, and the
    last active administrator can be neither deactivated nor demoted.
    """
    user = await get_user(db, user_id)
    payload = data.model_dump(exclude_unset=True)

    # Identity fields and password of externally managed (OIDC) accounts are
    # owned by the identity provider; only local authorization (roles, active
    # status) may be changed here.
    if user.auth_source != "local" and {"email", "first_name", "last_name", "password"} & (
        payload.keys()
    ):
        raise UnprocessableError(
            "Email, name and password of externally managed accounts cannot be changed here"
        )

    if "email" in payload and payload["email"] != user.email:
        if (await db.exec(select(User).where(User.email == payload["email"]))).one_or_none():
            raise UnprocessableError("Email already in use")

    new_roles = await load_roles(db, payload["role_ids"]) if "role_ids" in payload else None

    # Guard against locking every admin out: block deactivating or demoting
    # this user if they are currently the last active administrator.
    if user.active and user.has_role("admin"):
        will_be_active = payload.get("active", user.active)
        will_be_admin = any(r.name == "admin" for r in new_roles) if new_roles is not None else True
        if not (will_be_active and will_be_admin) and await count_active_admins(db) <= 1:
            raise BadRequestError("Cannot deactivate or demote the last active administrator")

    if new_roles is not None:
        user.roles = new_roles
        payload.pop("role_ids")

    new_password = payload.pop("password", None)
    if new_password:
        # The password policy is enforced by UserUpdate.
        user.hashed_password = await to_thread.run_sync(hash_password, new_password)
        # A reset ends every access given before: sessions and access tokens.
        user.revoke_sessions()
        await delete_tokens(db, user_id)
        # Set by an administrator for someone else: to be replaced at next login.
        user.must_change_password = user.id != actor.id

    user.sqlmodel_update(payload)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def delete_user(db: AsyncSession, user_id: int, actor: User) -> str:
    """Delete user ``user_id`` with their access tokens and return their username.

    The tokens go in the same transaction: SQLite may give the id of a deleted
    user to the next account, which a token left behind would then open.
    ``actor`` cannot delete their own account, and the last active administrator
    cannot be deleted.
    """
    if user_id == actor.id:
        raise BadRequestError("Cannot delete your own account")
    user = await get_user(db, user_id)
    await ensure_not_last_active_admin(db, user)
    username = user.username
    await delete_tokens(db, user_id)
    await db.delete(user)
    await db.commit()
    return username
