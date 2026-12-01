"""Escritura y verificación de la auditoría encadenada.

hash = SHA-256(prev_hash || JSON canónico de la fila). Las inserciones se serializan con un lock
transaccional de PostgreSQL para que la cadena sea lineal aunque haya peticiones concurrentes.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from vision.audit.models import AuditLog
from vision.core import clock

_AUDIT_LOCK_KEY = 7_242_001
GENESIS = b"\x00" * 32


@dataclass(frozen=True)
class Actor:
    user_id: uuid.UUID | None = None
    label: str | None = None
    ip: str | None = None
    user_agent: str | None = None


def _canonical(row: dict) -> bytes:
    return json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode()


def _row_payload(
    occurred_at: datetime, actor: Actor, action: str, entity_type: str | None, entity_id: str | None,
    details: dict,
) -> dict:
    return {
        "occurred_at": occurred_at.isoformat(),
        "actor_user_id": str(actor.user_id) if actor.user_id else None,
        "actor_label": actor.label,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "ip": actor.ip,
        "details": details,
    }


async def record(
    db: AsyncSession,
    actor: Actor,
    action: str,
    *,
    entity_type: str | None = None,
    entity_id: str | uuid.UUID | None = None,
    details: dict | None = None,
) -> None:
    details = details or {}
    eid = str(entity_id) if entity_id is not None else None
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _AUDIT_LOCK_KEY})
    prev = (await db.execute(select(AuditLog.hash).order_by(AuditLog.id.desc()).limit(1))).scalar()
    prev = prev or GENESIS
    occurred_at = clock.now()
    payload = _row_payload(occurred_at, actor, action, entity_type, eid, details)
    digest = hashlib.sha256(prev + _canonical(payload)).digest()
    db.add(
        AuditLog(
            occurred_at=occurred_at,
            actor_user_id=actor.user_id,
            actor_label=actor.label,
            action=action,
            entity_type=entity_type,
            entity_id=eid,
            ip=actor.ip,
            user_agent=actor.user_agent,
            details=details,
            prev_hash=prev,
            hash=digest,
        )
    )
    await db.flush()


async def verify_chain(db: AsyncSession) -> tuple[bool, int | None]:
    """Recorre toda la cadena. Devuelve (íntegra, id de la primera fila inválida)."""
    prev = GENESIS
    result = await db.stream(select(AuditLog).order_by(AuditLog.id))
    async for (row,) in result:
        actor = Actor(row.actor_user_id, row.actor_label, str(row.ip) if row.ip else None)
        payload = _row_payload(row.occurred_at, actor, row.action, row.entity_type, row.entity_id, row.details)
        if row.prev_hash != prev or hashlib.sha256(prev + _canonical(payload)).digest() != row.hash:
            return False, row.id
        prev = row.hash
    return True, None
