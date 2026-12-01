"""Endpoints de autenticación: login, logout, sesión actual, cambio de contraseña y desafío."""

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from vision.audit import service as audit
from vision.audit.service import Actor
from vision.auth import challenge, sessions, throttle
from vision.auth.deps import Ctx, check_origin, client_ip, current_allow_pending
from vision.authz.permissions import effective_permissions
from vision.core import clock
from vision.core.config import get_settings
from vision.core.security import hash_password, needs_rehash, password_problems, verify_password
from vision.db.session import get_db
from vision.modules.identity.models import User, UserStatus
from vision.modules.identity.schemas import MeOut, user_out

router = APIRouter(prefix="/api/auth", tags=["auth"])

GENERIC_FAILURE = "Usuario o contraseña incorrectos."
LOCKED = "Demasiados intentos. Espera a que termine la cuenta regresiva."


class LoginIn(BaseModel):
    identifier: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    challenge_token: str | None = Field(default=None, max_length=512)
    challenge_nonce: str | None = Field(default=None, max_length=32)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


def _me(user: User, csrf: str) -> MeOut:
    return MeOut(
        user=user_out(user),
        permissions=sorted(effective_permissions(user)),
        csrf_token=csrf,
        must_change_password=user.must_change_password,
    )


@router.post("/login", response_model=MeOut, responses={401: {}, 429: {}})
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)):
    check_origin(request)
    identifier = body.identifier.strip().lower()
    ip = client_ip(request)
    ua = request.headers.get("user-agent")
    anon = Actor(None, identifier[:150], ip, ua)
    keys = throttle.keys_for(identifier, ip)

    # Las respuestas de error se devuelven (no se lanzan) para que la transacción se confirme y los
    # contadores y la auditoría queden guardados.
    st = await throttle.check(db, keys)
    if st.retry_after:
        await audit.record(db, anon, "auth.login_blocked", details={"retry_after": st.retry_after})
        return JSONResponse(
            {"detail": LOCKED, "code": "locked", "retry_after": st.retry_after},
            status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(st.retry_after)},
        )
    if st.challenge_required and not challenge.verify(body.challenge_token, body.challenge_nonce):
        await audit.record(db, anon, "auth.challenge_required")
        return JSONResponse(
            {"detail": "Se requiere una verificación adicional.", "code": "challenge_required"},
            status.HTTP_401_UNAUTHORIZED,
        )

    user = (
        await db.execute(
            select(User).where(
                or_(User.username == identifier, User.email == identifier), User.deleted_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    password_ok = verify_password(user.password_hash if user else None, body.password)

    if user is not None and password_ok and user.status == UserStatus.active:
        await throttle.register_success(db, keys)
        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(body.password)
        token, sess = await sessions.create(db, user, ip, ua)
        user.last_login_at = clock.now()
        user.last_login_ip = ip
        await audit.record(db, Actor(user.id, user.username, ip, ua), "auth.login_success",
                           entity_type="user", entity_id=user.id)
        response.set_cookie(
            sessions.cookie_name(), token,
            max_age=get_settings().session_absolute_hours * 3600,
            httponly=True, secure=get_settings().cookie_secure, samesite="strict", path="/",
        )
        return _me(user, sess.csrf_token)

    reason = "unknown_user" if user is None else ("disabled" if password_ok else "bad_password")
    st = await throttle.register_failure(db, keys)
    await audit.record(db, anon, "auth.login_failed", entity_type="user",
                       entity_id=user.id if user else None, details={"reason": reason})
    if st.retry_after:
        await audit.record(db, anon, "auth.lockout", details={"retry_after": st.retry_after})
        return JSONResponse(
            {"detail": LOCKED, "code": "locked", "retry_after": st.retry_after},
            status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(st.retry_after)},
        )
    return JSONResponse(
        {"detail": GENERIC_FAILURE, "code": "invalid_credentials",
         "attempts_remaining": st.attempts_remaining},
        status.HTTP_401_UNAUTHORIZED,
    )


@router.get("/challenge")
async def get_challenge() -> dict:
    return challenge.issue()


@router.get("/me", response_model=MeOut)
async def me(ctx: Ctx = Depends(current_allow_pending)) -> MeOut:
    return _me(ctx.user, ctx.session.csrf_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response, ctx: Ctx = Depends(current_allow_pending),
                 db: AsyncSession = Depends(get_db)) -> Response:
    await sessions.revoke(db, ctx.session, "logout")
    await audit.record(db, ctx.actor, "auth.logout", entity_type="user", entity_id=ctx.user.id)
    response.status_code = status.HTTP_204_NO_CONTENT
    response.delete_cookie(sessions.cookie_name(), path="/", secure=get_settings().cookie_secure,
                           httponly=True, samesite="strict")
    return response


@router.post("/change-password", response_model=MeOut)
async def change_password(body: ChangePasswordIn, ctx: Ctx = Depends(current_allow_pending),
                          db: AsyncSession = Depends(get_db)):
    user = ctx.user
    if not verify_password(user.password_hash, body.current_password):
        await audit.record(db, ctx.actor, "auth.password_change_failed", entity_type="user", entity_id=user.id)
        return JSONResponse({"detail": "La contraseña actual no es correcta.", "field": "current_password"},
                            status.HTTP_400_BAD_REQUEST)
    problems = password_problems(body.new_password, username=user.username, email=user.email,
                                 full_name=user.full_name)
    if body.new_password == body.current_password:
        problems.append("Debe ser distinta de la contraseña actual.")
    if problems:
        return JSONResponse({"detail": " ".join(problems), "field": "new_password"},
                            status.HTTP_400_BAD_REQUEST)
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.password_changed_at = clock.now()
    revoked = await sessions.revoke_all_for_user(db, user.id, "password_change", except_session=ctx.session.id)
    await audit.record(db, ctx.actor, "auth.password_changed", entity_type="user", entity_id=user.id,
                       details={"other_sessions_revoked": revoked})
    return _me(user, ctx.session.csrf_token)
