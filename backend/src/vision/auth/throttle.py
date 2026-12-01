"""Limitación de intentos de inicio de sesión en tres ámbitos (docs/03-seguridad-roles.md §3.6).

- cuenta+IP: 3 fallos consecutivos -> bloqueo de 30 s. Un éxito lo reinicia. Es la regla visible.
- IP: muchos fallos en una ventana (contra cualquier cuenta) -> bloqueo progresivo de la IP.
- cuenta: muchos fallos desde varias IP -> NO se bloquea la cuenta; se exige un desafío de prueba de
  trabajo, para que un tercero no pueda dejar a la víctima sin acceso.

Las claves son HMAC del identificador normalizado, existan o no las cuentas.
"""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from vision.core import clock
from vision.core.config import get_settings
from vision.core.security import keyed_hash
from vision.modules.identity.models import AuthThrottle, ThrottleScope

IP_LOCK_STEPS_MIN = [1, 5, 15]


@dataclass
class Keys:
    account_ip: bytes
    ip: bytes
    account: bytes


def keys_for(identifier: str, ip: str) -> Keys:
    return Keys(
        account_ip=keyed_hash("acct-ip", identifier, ip),
        ip=keyed_hash("ip", ip),
        account=keyed_hash("acct", identifier),
    )


@dataclass
class Status:
    retry_after: int = 0           # segundos de bloqueo restantes (0 = sin bloqueo)
    attempts_remaining: int | None = None
    challenge_required: bool = False


async def _get(db: AsyncSession, scope: ThrottleScope, key: bytes, now: datetime) -> AuthThrottle:
    await db.execute(
        insert(AuthThrottle)
        .values(scope=scope, key_hash=key, failures=0, window_started_at=now, lock_level=0, updated_at=now)
        .on_conflict_do_nothing()
    )
    row = (
        await db.execute(
            select(AuthThrottle)
            .where(AuthThrottle.scope == scope, AuthThrottle.key_hash == key)
            .with_for_update()
        )
    ).scalar_one()
    return row


def _remaining(locked_until: datetime | None, now: datetime) -> int:
    if locked_until is None or locked_until <= now:
        return 0
    return max(1, math.ceil((locked_until - now).total_seconds()))


async def check(db: AsyncSession, keys: Keys) -> Status:
    now = clock.now()
    s = get_settings()
    ai = await _get(db, ThrottleScope.account_ip, keys.account_ip, now)
    ip = await _get(db, ThrottleScope.ip, keys.ip, now)
    acct = await _get(db, ThrottleScope.account, keys.account, now)
    retry = max(_remaining(ai.locked_until, now), _remaining(ip.locked_until, now))
    in_window = now - acct.window_started_at < timedelta(minutes=s.account_window_minutes)
    challenge = in_window and acct.failures >= s.account_max_failures
    return Status(retry_after=retry, challenge_required=challenge)


async def register_failure(db: AsyncSession, keys: Keys) -> Status:
    """Cuenta un fallo en los tres ámbitos y devuelve el bloqueo resultante."""
    now = clock.now()
    s = get_settings()

    ai = await _get(db, ThrottleScope.account_ip, keys.account_ip, now)
    ai.failures += 1
    if ai.failures >= s.login_max_failures:
        ai.locked_until = now + timedelta(seconds=s.login_lock_seconds)
        ai.failures = 0
    ai.updated_at = now

    ip = await _get(db, ThrottleScope.ip, keys.ip, now)
    if now - ip.window_started_at >= timedelta(minutes=s.ip_window_minutes):
        ip.failures, ip.window_started_at = 0, now
        if ip.locked_until is None or ip.locked_until <= now - timedelta(hours=1):
            ip.lock_level = 0
    ip.failures += 1
    if ip.failures >= s.ip_max_failures:
        step = IP_LOCK_STEPS_MIN[min(ip.lock_level, len(IP_LOCK_STEPS_MIN) - 1)]
        ip.locked_until = now + timedelta(minutes=step)
        ip.lock_level += 1
        ip.failures, ip.window_started_at = 0, now
    ip.updated_at = now

    acct = await _get(db, ThrottleScope.account, keys.account, now)
    if now - acct.window_started_at >= timedelta(minutes=s.account_window_minutes):
        acct.failures, acct.window_started_at = 0, now
    acct.failures += 1
    acct.updated_at = now

    await db.flush()
    in_window = now - acct.window_started_at < timedelta(minutes=s.account_window_minutes)
    retry = max(_remaining(ai.locked_until, now), _remaining(ip.locked_until, now))
    return Status(
        retry_after=retry,
        attempts_remaining=0 if retry else s.login_max_failures - ai.failures,
        challenge_required=in_window and acct.failures >= s.account_max_failures,
    )


async def register_success(db: AsyncSession, keys: Keys) -> None:
    """Un éxito reinicia el contador cuenta+IP y el de la cuenta (no el de la IP)."""
    await db.execute(
        delete(AuthThrottle).where(
            ((AuthThrottle.scope == ThrottleScope.account_ip) & (AuthThrottle.key_hash == keys.account_ip))
            | ((AuthThrottle.scope == ThrottleScope.account) & (AuthThrottle.key_hash == keys.account))
        )
    )

