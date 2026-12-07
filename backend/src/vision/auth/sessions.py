import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from vision.core import clock
from vision.core.config import get_settings
from vision.core.security import new_token, sha256
from vision.modules.identity.models import AuthSession, User, UserStatus


def cookie_name() -> str:
    # El prefijo __Host- exige Secure; sin HTTPS (solo desarrollo) se usa un nombre simple.
    return "__Host-vision_session" if get_settings().cookie_secure else "vision_session"

TOUCH_INTERVAL = timedelta(seconds=60)


async def create(db: AsyncSession, user: User, ip: str | None, user_agent: str | None) -> tuple[str, AuthSession]:
    s = get_settings()
    now = clock.now()
    token = new_token()
    sess = AuthSession(
        token_hash=sha256(token),
        user_id=user.id,
        csrf_token=new_token(),
        created_at=now,
        last_seen_at=now,
        idle_expires_at=now + timedelta(minutes=s.session_idle_minutes),
        absolute_expires_at=now + timedelta(hours=s.session_absolute_hours),
        ip=ip,
        user_agent=(user_agent or "")[:400] or None,
    )
    db.add(sess)
    await db.flush()
    return token, sess


async def resolve(db: AsyncSession, token: str | None) -> AuthSession | None:
    """Devuelve la sesión válida asociada al token o None. Extiende la caducidad por inactividad."""
    if not token or len(token) > 100:
        return None
    sess = (
        await db.execute(select(AuthSession).where(AuthSession.token_hash == sha256(token)))
    ).scalar_one_or_none()
    now = clock.now()
    if (
        sess is None
        or sess.revoked_at is not None
        or sess.idle_expires_at <= now
        or sess.absolute_expires_at <= now
        or sess.user.status != UserStatus.active
        or sess.user.deleted_at is not None
    ):
        return None
    if now - sess.last_seen_at >= TOUCH_INTERVAL:
        sess.last_seen_at = now
        sess.idle_expires_at = min(
            now + timedelta(minutes=get_settings().session_idle_minutes), sess.absolute_expires_at
        )
    return sess


async def revoke(db: AsyncSession, sess: AuthSession, reason: str) -> None:
    sess.revoked_at = clock.now()
    sess.revoked_reason = reason
    await db.flush()


async def revoke_all_for_user(
    db: AsyncSession, user_id: uuid.UUID, reason: str, *, except_session: uuid.UUID | None = None
) -> int:
    stmt = (
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=clock.now(), revoked_reason=reason)
    )
    if except_session is not None:
        stmt = stmt.where(AuthSession.id != except_session)
    result = await db.execute(stmt)
    return result.rowcount or 0

