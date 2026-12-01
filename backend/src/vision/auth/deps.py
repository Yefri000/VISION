"""Dependencias de FastAPI: IP del cliente, sesión actual, CSRF y exigencia de permisos."""

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from vision.audit.service import Actor
from vision.auth import sessions
from vision.authz.permissions import effective_permissions
from vision.core.config import get_settings
from vision.core.security import constant_time_equals
from vision.db.session import get_db
from vision.modules.identity.models import AuthSession, User

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def client_ip(request: Request) -> str:
    if get_settings().trust_proxy_headers:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "0.0.0.0"


def check_origin(request: Request) -> None:
    """Rechaza peticiones que modifican datos desde otro origen (defensa en profundidad junto a CSRF)."""
    if request.method not in UNSAFE_METHODS:
        return
    origin = request.headers.get("origin")
    if origin is None:
        return  # clientes no navegador; la cookie SameSite=Strict + CSRF siguen protegiendo
    host_origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
    if origin != host_origin and origin not in get_settings().allowed_origins:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Origen no permitido.")


@dataclass
class Ctx:
    session: AuthSession
    user: User
    permissions: set[str]
    actor: Actor


async def _context(request: Request, db: AsyncSession, *, allow_pending_password: bool) -> Ctx:
    sess = await sessions.resolve(db, request.cookies.get(sessions.cookie_name()))
    if sess is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "La sesión no es válida o ha caducado.")
    if request.method in UNSAFE_METHODS:
        check_origin(request)
        sent = request.headers.get("x-csrf-token", "")
        if not constant_time_equals(sent, sess.csrf_token):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Falta el token CSRF o no es válido.")
    if sess.user.must_change_password and not allow_pending_password:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Debes cambiar tu contraseña temporal.")
    user = sess.user
    actor = Actor(user.id, user.username, client_ip(request), request.headers.get("user-agent"))
    return Ctx(sess, user, effective_permissions(user), actor)


async def current(request: Request, db: AsyncSession = Depends(get_db)) -> Ctx:
    return await _context(request, db, allow_pending_password=False)


async def current_allow_pending(request: Request, db: AsyncSession = Depends(get_db)) -> Ctx:
    """Para /auth/me, /auth/logout y /auth/change-password: permitidos con contraseña temporal."""
    return await _context(request, db, allow_pending_password=True)


def require(*codes: str) -> Callable:
    """Exige todos los permisos indicados. Se valida en el servidor en cada petición."""

    async def dep(ctx: Ctx = Depends(current)) -> Ctx:
        missing = [c for c in codes if c not in ctx.permissions]
        if missing:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No tienes permiso para esta acción.")
        return ctx

    dep.required_permissions = codes  # type: ignore[attr-defined]
    return dep

