"""Reglas de negocio compartidas por la API y el servicio de visión.

- La identificación y la autorización son resultados distintos (docs/01-arquitectura.md §1.4).
- Solo las entradas se evalúan contra las reglas de acceso; las salidas se registran sin evaluar.
"""

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from vision.core.timeutil import tz
from vision.modules.access.models import AccessPoint, VisitAuthorization, VisitStatus
from vision.modules.operations import settings_service
from vision.modules.operations.models import (
    Alert,
    AlertPriority,
    AlertType,
    AuthorizationResult,
    Direction,
    IdentificationResult,
    Movement,
    MovementSource,
)
from vision.modules.persons.models import Person, PersonPresence, PersonStatus

DEFAULT_PRIORITY = {
    AlertType.unknown_person: AlertPriority.high,
    AlertType.inactive_person: AlertPriority.medium,
    AlertType.suspended_person: AlertPriority.high,
    AlertType.uncertain_match: AlertPriority.medium,
    AlertType.camera_offline: AlertPriority.high,
    AlertType.processing_error: AlertPriority.medium,
    AlertType.repeated_attempts: AlertPriority.high,
    AlertType.pending_review: AlertPriority.low,
    AlertType.unauthorized_entry: AlertPriority.high,
}


async def notify(db: AsyncSession, kind: str, **data) -> None:
    """Evento en vivo para el WebSocket (se entrega al confirmar la transacción)."""
    payload = json.dumps({"type": kind, **data}, default=str)[:7900]
    await db.execute(text("SELECT pg_notify('vision_events', :p)"), {"p": payload})


async def create_alert(
    db: AsyncSession,
    type_: AlertType,
    description: str,
    *,
    priority: AlertPriority | None = None,
    person_id: uuid.UUID | None = None,
    access_point_id: uuid.UUID | None = None,
    camera_id: uuid.UUID | None = None,
    recognition_event_id: uuid.UUID | None = None,
    movement_id: uuid.UUID | None = None,
    evidence_id: uuid.UUID | None = None,
) -> Alert:
    alert = Alert(
        type=type_, priority=priority or DEFAULT_PRIORITY[type_], description=description,
        person_id=person_id, access_point_id=access_point_id, camera_id=camera_id,
        recognition_event_id=recognition_event_id, movement_id=movement_id, evidence_id=evidence_id,
    )
    db.add(alert)
    await db.flush()
    await notify(db, "alert", id=str(alert.id), number=alert.number, alert_type=type_.value,
                 priority=alert.priority.value, description=description)
    return alert


@dataclass
class Decision:
    result: AuthorizationResult
    reason: str


async def evaluate_entry(db: AsyncSession, person: Person | None, access_point_id: uuid.UUID, at: datetime,
                         identification: IdentificationResult) -> Decision:
    if identification == IdentificationResult.unknown:
        return Decision(AuthorizationResult.denied, "Persona desconocida")
    if identification == IdentificationResult.uncertain:
        return Decision(AuthorizationResult.not_evaluated, "Coincidencia incierta: pendiente de revisión")
    if identification == IdentificationResult.technical_error or person is None:
        return Decision(AuthorizationResult.not_evaluated, "Error técnico de identificación")
    if person.status == PersonStatus.suspended:
        return Decision(AuthorizationResult.denied, "Persona suspendida")
    if person.status == PersonStatus.inactive:
        return Decision(AuthorizationResult.denied, "Persona inactiva")
    point = await db.get(AccessPoint, access_point_id)
    if point is None or not point.is_active:
        return Decision(AuthorizationResult.denied, "Punto de acceso inactivo")
    if not person.category.is_visitor:
        return Decision(AuthorizationResult.authorized, f"{person.category.name} activo")

    auths = (await db.execute(select(VisitAuthorization).where(
        VisitAuthorization.visitor_person_id == person.id,
        VisitAuthorization.status == VisitStatus.active,
        VisitAuthorization.valid_from <= at,
        VisitAuthorization.valid_until > at,
    ))).scalars().all()
    if not auths:
        return Decision(AuthorizationResult.denied, "Visitante sin autorización vigente")
    local = at.astimezone(tz())
    reasons = []
    for a in auths:
        if a.access_point_ids and access_point_id not in a.access_point_ids:
            reasons.append("punto de acceso no autorizado")
            continue
        if a.weekdays and local.isoweekday() not in a.weekdays:
            reasons.append("día no autorizado")
            continue
        if a.daily_start and a.daily_end and not (a.daily_start <= local.time() <= a.daily_end):
            reasons.append("fuera del horario autorizado")
            continue
        return Decision(AuthorizationResult.authorized, "Visita autorizada")
    return Decision(AuthorizationResult.denied, "Visitante: " + ", ".join(sorted(set(reasons))))


async def dedupe_window(db: AsyncSession, access_point_id: uuid.UUID) -> int:
    point = await db.get(AccessPoint, access_point_id)
    if point and point.dedupe_seconds:
        return point.dedupe_seconds
    return int((await settings_service.get_all(db))["movements.dedupe_seconds"])


async def is_duplicate(db: AsyncSession, person_id: uuid.UUID, access_point_id: uuid.UUID, direction: Direction,
                       at: datetime, denied: bool = False) -> bool:
    """Un intento denegado no bloquea un ingreso autorizado posterior (y viceversa)."""
    window = await dedupe_window(db, access_point_id)
    same_outcome = (Movement.authorization_result == AuthorizationResult.denied) if denied else         (Movement.authorization_result != AuthorizationResult.denied)
    q = select(Movement.id).where(same_outcome, 
        Movement.person_id == person_id, Movement.access_point_id == access_point_id,
        Movement.direction == direction,
        Movement.occurred_at > at - timedelta(seconds=window), Movement.occurred_at <= at + timedelta(seconds=window),
    ).limit(1)
    return (await db.execute(q)).first() is not None


async def update_presence(db: AsyncSession, person_id: uuid.UUID, direction: Direction, at: datetime,
                          access_point_id: uuid.UUID) -> None:
    stmt = insert(PersonPresence).values(person_id=person_id, inside=direction == Direction.entry,
                                         last_movement_at=at, last_access_point_id=access_point_id)
    stmt = stmt.on_conflict_do_update(
        index_elements=[PersonPresence.person_id],
        set_={"inside": stmt.excluded.inside, "last_movement_at": stmt.excluded.last_movement_at,
              "last_access_point_id": stmt.excluded.last_access_point_id},
        where=PersonPresence.last_movement_at <= stmt.excluded.last_movement_at,
    )
    await db.execute(stmt)


async def register_movement(
    db: AsyncSession,
    *,
    person: Person | None,
    direction: Direction,
    access_point_id: uuid.UUID,
    occurred_at: datetime,
    identification: IdentificationResult,
    source: MovementSource,
    camera_id: uuid.UUID | None = None,
    recognition_event_id: uuid.UUID | None = None,
    evidence_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
    note: str | None = None,
    check_duplicates: bool = True,
) -> Movement | None:
    """Registra un movimiento (o None si es duplicado), actualiza la presencia y genera alertas."""
    if direction == Direction.entry:
        decision = await evaluate_entry(db, person, access_point_id, occurred_at, identification)
    else:
        decision = Decision(AuthorizationResult.not_evaluated, "Salida")
    if person is not None and check_duplicates and await is_duplicate(
        db, person.id, access_point_id, direction, occurred_at, decision.result == AuthorizationResult.denied
    ):
        return None
    mv = Movement(
        person_id=person.id if person else None, direction=direction, occurred_at=occurred_at,
        access_point_id=access_point_id, camera_id=camera_id, recognition_event_id=recognition_event_id,
        identification_result=identification, authorization_result=decision.result,
        authorization_reason=decision.reason, source=source, evidence_id=evidence_id, created_by=created_by, note=note,
    )
    db.add(mv)
    await db.flush()

    # La presencia solo cambia con movimientos de personas identificadas.
    if person is not None and identification == IdentificationResult.identified and (
        direction == Direction.exit or decision.result == AuthorizationResult.authorized or source == MovementSource.manual
    ):
        await update_presence(db, person.id, direction, occurred_at, access_point_id)

    if direction == Direction.entry and decision.result == AuthorizationResult.denied:
        if person is None:
            atype, desc = AlertType.unknown_person, "Persona desconocida intentó ingresar."
        elif person.status == PersonStatus.suspended:
            atype, desc = AlertType.suspended_person, f"{person.full_name} (suspendida) intentó ingresar."
        elif person.status == PersonStatus.inactive:
            atype, desc = AlertType.inactive_person, f"{person.full_name} (inactiva) intentó ingresar."
        else:
            atype, desc = AlertType.unauthorized_entry, f"{person.full_name}: {decision.reason}."
        await create_alert(db, atype, desc, person_id=person.id if person else None, access_point_id=access_point_id,
                           camera_id=camera_id, recognition_event_id=recognition_event_id, movement_id=mv.id,
                           evidence_id=evidence_id)

    await notify(db, "movement", id=str(mv.id), direction=direction.value,
                 person=person.full_name if person else None, access_point_id=str(access_point_id),
                 authorization=decision.result.value, identification=identification.value,
                 occurred_at=occurred_at.isoformat())
    return mv
