"""Administración de usuarios y consulta de roles (docs/03-seguridad-roles.md)."""

import secrets
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from vision.audit import service as audit
from vision.auth import sessions
from vision.auth.deps import Ctx, require
from vision.authz.catalog import ADMIN_ROLE, PERMISSIONS, ROLES
from vision.authz.permissions import effective_permissions
from vision.core import clock
from vision.core.security import generate_temporary_password, hash_password, password_problems
from vision.db.session import get_db
from vision.modules.identity.models import (
    Permission,
    Role,
    User,
    UserPermissionOverride,
    UserStatus,
)
from vision.modules.identity.schemas import (
    OverrideOut,
    OverridesIn,
    PasswordResetOut,
    PermissionOut,
    RoleOut,
    UserCreate,
    UserCreated,
    UserOut,
    UserPage,
    UserPermissionsOut,
    UserUpdate,
    user_out,
)

router = APIRouter(prefix="/api", tags=["users"])

_ADMIN_LOCK_KEY = 7_242_002


def _conflict(field: str, message: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, {"field": field, "message": message})


async def _load(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = (
        await db.execute(
            select(User).where(User.id == user_id, User.deleted_at.is_(None)).execution_options(
                populate_existing=True
            )
        )
    ).unique().scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "El usuario no existe.")
    return user


async def _role(db: AsyncSession, role_id: uuid.UUID) -> Role:
    role = await db.get(Role, role_id)
    if role is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {"field": "role_id", "message": "El rol no existe."})
    return role


async def _ensure_not_last_admin(db: AsyncSession, user: User) -> None:
    """Impide dejar el sistema sin administradores activos. Serializado con un lock transaccional."""
    if user.role.code != ADMIN_ROLE or user.status != UserStatus.active:
        return
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _ADMIN_LOCK_KEY})
    count = (
        await db.execute(
            select(func.count()).select_from(User).join(Role, User.role_id == Role.id).where(
                Role.code == ADMIN_ROLE, User.status == UserStatus.active, User.deleted_at.is_(None)
            )
        )
    ).scalar_one()
    if count <= 1:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "No se puede: es el último administrador activo. Crea o activa otro administrador primero.",
        )


def _not_self(ctx: Ctx, user: User, what: str) -> None:
    if user.id == ctx.user.id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"No puedes {what} tu propia cuenta.")


async def _unique(db: AsyncSession, *, username: str | None, email: str | None, exclude: uuid.UUID | None) -> None:
    for field, value, col, msg in (
        ("username", username, User.username, "Ese nombre de usuario ya está en uso."),
        ("email", email, User.email, "Ese correo ya está registrado."),
    ):
        if value is None:
            continue
        q = select(User.id).where(col == value)
        if exclude:
            q = q.where(User.id != exclude)
        if (await db.execute(q)).first():
            raise _conflict(field, msg)


@router.get("/users", response_model=UserPage)
async def list_users(
    q: str | None = Query(default=None, max_length=100),
    role: str | None = None,
    status_: UserStatus | None = Query(default=None, alias="status"),
    sort: Literal["name", "-created", "-last_login"] = "name",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    ctx: Ctx = Depends(require("users.view")),
    db: AsyncSession = Depends(get_db),
) -> UserPage:
    stmt = select(User).join(Role, User.role_id == Role.id).where(User.deleted_at.is_(None))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.full_name.ilike(like), User.username.ilike(like), User.email.ilike(like)))
    if role:
        stmt = stmt.where(Role.code == role)
    if status_:
        stmt = stmt.where(User.status == status_)
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    order = {
        "name": [User.full_name.asc()],
        "-created": [User.created_at.desc()],
        "-last_login": [User.last_login_at.desc().nulls_last()],
    }[sort]
    rows = (
        await db.execute(stmt.order_by(*order, User.id).offset((page - 1) * page_size).limit(page_size))
    ).unique().scalars().all()
    return UserPage(items=[user_out(u) for u in rows], total=total, page=page, page_size=page_size)


@router.post("/users", response_model=UserCreated, status_code=status.HTTP_201_CREATED)
async def create_user(body: UserCreate, ctx: Ctx = Depends(require("users.manage")),
                      db: AsyncSession = Depends(get_db)) -> UserCreated:
    role = await _role(db, body.role_id)
    if role.code == ADMIN_ROLE and "users.manage_permissions" not in ctx.permissions:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No puedes crear administradores.")
    await _unique(db, username=body.username, email=str(body.email).lower(), exclude=None)
    temp = body.temporary_password or generate_temporary_password()
    problems = password_problems(temp, username=body.username, email=str(body.email), full_name=body.full_name)
    if problems:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY,
                            {"field": "temporary_password", "message": " ".join(problems)})
    user = User(
        username=body.username, email=str(body.email).lower(), full_name=body.full_name,
        role_id=role.id, password_hash=hash_password(temp), must_change_password=True,
        status=UserStatus.active if body.active else UserStatus.disabled, created_by=ctx.user.id,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        raise _conflict("username", "El nombre de usuario o el correo ya existen.") from None
    user = await _load(db, user.id)
    await audit.record(db, ctx.actor, "users.create", entity_type="user", entity_id=user.id,
                       details={"username": user.username, "email": user.email, "role": role.code,
                                "status": user.status.value})
    return UserCreated(user=user_out(user), temporary_password=temp)


@router.get("/users/{user_id}", response_model=UserOut)
async def get_user(user_id: uuid.UUID, ctx: Ctx = Depends(require("users.view")),
                   db: AsyncSession = Depends(get_db)) -> UserOut:
    return user_out(await _load(db, user_id))


@router.patch("/users/{user_id}", response_model=UserOut)
async def update_user(user_id: uuid.UUID, body: UserUpdate, ctx: Ctx = Depends(require("users.manage")),
                      db: AsyncSession = Depends(get_db)) -> UserOut:
    user = await _load(db, user_id)
    before = {"username": user.username, "email": user.email, "full_name": user.full_name, "role": user.role.code}
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    if "email" in changes:
        changes["email"] = str(changes["email"]).lower()
    await _unique(db, username=changes.get("username"), email=changes.get("email"), exclude=user.id)

    role_changed = "role_id" in changes and changes["role_id"] != user.role_id
    if role_changed:
        if "users.manage_permissions" not in ctx.permissions:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No tienes permiso para cambiar roles.")
        _not_self(ctx, user, "cambiar el rol de")
        new_role = await _role(db, changes["role_id"])
        if new_role.code != ADMIN_ROLE:
            await _ensure_not_last_admin(db, user)

    for k, v in changes.items():
        setattr(user, k, v)
    await db.flush()
    if role_changed:
        await sessions.revoke_all_for_user(db, user.id, "role_change")
    user = await _load(db, user.id)
    after = {"username": user.username, "email": user.email, "full_name": user.full_name, "role": user.role.code}
    diff = {k: {"from": before[k], "to": after[k]} for k in before if before[k] != after[k]}
    if diff:
        await audit.record(db, ctx.actor, "users.role_change" if role_changed else "users.update",
                           entity_type="user", entity_id=user.id, details=diff)
    return user_out(user)


@router.post("/users/{user_id}/disable", response_model=UserOut)
async def disable_user(user_id: uuid.UUID, ctx: Ctx = Depends(require("users.manage")),
                       db: AsyncSession = Depends(get_db)) -> UserOut:
    user = await _load(db, user_id)
    _not_self(ctx, user, "desactivar")
    if user.status == UserStatus.disabled:
        return user_out(user)
    await _ensure_not_last_admin(db, user)
    user.status, user.disabled_at, user.disabled_by = UserStatus.disabled, clock.now(), ctx.user.id
    revoked = await sessions.revoke_all_for_user(db, user.id, "disabled")
    await audit.record(db, ctx.actor, "users.disable", entity_type="user", entity_id=user.id,
                       details={"sessions_revoked": revoked})
    return user_out(user)


@router.post("/users/{user_id}/enable", response_model=UserOut)
async def enable_user(user_id: uuid.UUID, ctx: Ctx = Depends(require("users.manage")),
                      db: AsyncSession = Depends(get_db)) -> UserOut:
    user = await _load(db, user_id)
    if user.status == UserStatus.active:
        return user_out(user)
    user.status, user.disabled_at, user.disabled_by = UserStatus.active, None, None
    await audit.record(db, ctx.actor, "users.enable", entity_type="user", entity_id=user.id)
    return user_out(user)


@router.post("/users/{user_id}/reset-password", response_model=PasswordResetOut)
async def reset_password(user_id: uuid.UUID, ctx: Ctx = Depends(require("users.manage")),
                         db: AsyncSession = Depends(get_db)) -> PasswordResetOut:
    user = await _load(db, user_id)
    _not_self(ctx, user, "restablecer desde aquí la contraseña de")
    temp = generate_temporary_password()
    user.password_hash = hash_password(temp)
    user.must_change_password = True
    user.password_changed_at = clock.now()
    revoked = await sessions.revoke_all_for_user(db, user.id, "password_reset")
    await audit.record(db, ctx.actor, "users.password_reset", entity_type="user", entity_id=user.id,
                       details={"sessions_revoked": revoked})
    return PasswordResetOut(temporary_password=temp)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(user_id: uuid.UUID, ctx: Ctx = Depends(require("users.manage")),
                      db: AsyncSession = Depends(get_db)) -> None:
    """Eliminación definitiva compatible con la trazabilidad: la cuenta se anonimiza y no puede volver
    a usarse; la auditoría conserva el nombre de usuario original en `actor_label`."""
    user = await _load(db, user_id)
    _not_self(ctx, user, "eliminar")
    await _ensure_not_last_admin(db, user)
    original = {"username": user.username, "email": user.email}
    short = user.id.hex[:12]
    user.username = f"eliminado-{short}"
    user.email = f"{user.id.hex}@eliminado.invalid"
    user.full_name = "Usuario eliminado"
    user.password_hash = hash_password(secrets.token_urlsafe(32))
    user.status = UserStatus.disabled
    user.deleted_at = clock.now()
    user.overrides.clear()
    await sessions.revoke_all_for_user(db, user.id, "deleted")
    await audit.record(db, ctx.actor, "users.delete", entity_type="user", entity_id=user.id, details=original)


# --- Roles y permisos -------------------------------------------------------------------------

@router.get("/roles", response_model=list[RoleOut])
async def list_roles(ctx: Ctx = Depends(require("users.view")), db: AsyncSession = Depends(get_db)) -> list[RoleOut]:
    counts = dict(
        (await db.execute(
            select(User.role_id, func.count()).where(User.deleted_at.is_(None)).group_by(User.role_id)
        )).all()
    )
    order = {code: i for i, code in enumerate(ROLES)}
    roles = sorted((await db.execute(select(Role))).scalars().all(), key=lambda r: order.get(r.code, 99))
    return [
        RoleOut(id=r.id, code=r.code, name=r.name, description=r.description,
                permissions=[p.code for p in r.permissions], user_count=counts.get(r.id, 0))
        for r in roles
    ]


@router.get("/permissions", response_model=list[PermissionOut])
async def list_permissions(ctx: Ctx = Depends(require("users.view")),
                           db: AsyncSession = Depends(get_db)) -> list[PermissionOut]:
    order = {p.code: i for i, p in enumerate(PERMISSIONS)}
    rows = sorted((await db.execute(select(Permission))).scalars().all(), key=lambda p: order.get(p.code, 999))
    return [PermissionOut(code=p.code, module=p.module, description=p.description, is_sensitive=p.is_sensitive)
            for p in rows]


def _perm_out(user: User) -> UserPermissionsOut:
    return UserPermissionsOut(
        role_permissions=sorted(p.code for p in user.role.permissions),
        overrides=[OverrideOut(permission=o.permission.code, effect=o.effect, reason=o.reason,
                               created_at=o.created_at) for o in user.overrides],
        effective=sorted(effective_permissions(user)),
    )


@router.get("/users/{user_id}/permissions", response_model=UserPermissionsOut)
async def get_user_permissions(user_id: uuid.UUID, ctx: Ctx = Depends(require("users.view")),
                               db: AsyncSession = Depends(get_db)) -> UserPermissionsOut:
    return _perm_out(await _load(db, user_id))


@router.put("/users/{user_id}/permissions", response_model=UserPermissionsOut)
async def set_user_permissions(user_id: uuid.UUID, body: OverridesIn,
                               ctx: Ctx = Depends(require("users.manage_permissions")),
                               db: AsyncSession = Depends(get_db)) -> UserPermissionsOut:
    user = await _load(db, user_id)
    _not_self(ctx, user, "modificar los permisos de")
    perms = {p.code: p for p in (await db.execute(select(Permission))).scalars().all()}
    seen: set[str] = set()
    for o in body.overrides:
        if o.permission not in perms:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Permiso desconocido: {o.permission}")
        if o.permission in seen:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Permiso repetido: {o.permission}")
        seen.add(o.permission)
        if o.effect.value == "grant" and o.permission not in ctx.permissions:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No puedes conceder un permiso que tú no tienes.")
    before = [(o.permission.code, o.effect.value) for o in user.overrides]
    user.overrides.clear()
    await db.flush()
    for o in body.overrides:
        user.overrides.append(UserPermissionOverride(
            permission_id=perms[o.permission].id, effect=o.effect, reason=o.reason, granted_by=ctx.user.id,
            created_at=clock.now(),
        ))
    await db.flush()
    # Los permisos se recalculan en cada petición: el cambio aplica de inmediato sin cerrar sesiones.
    user = await _load(db, user.id)
    await audit.record(db, ctx.actor, "users.permissions_change", entity_type="user", entity_id=user.id,
                       details={"before": before, "after": [(o.permission, o.effect.value) for o in body.overrides]})
    return _perm_out(user)
