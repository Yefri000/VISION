"""Movimientos, eventos de reconocimiento, alertas, evidencias, dashboard, configuración y auditoría."""

import uuid
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import case, func, literal_column, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from vision.audit import service as audit
from vision.audit.models import AuditLog
from vision.auth.deps import Ctx, require
from vision.core import clock
from vision.core.pagination import Page, paginate
from vision.core.timeutil import day_bounds, range_bounds, today, tz
from vision.db.session import get_db
from vision.modules.access.models import AccessPoint, Camera, CameraStatus
from vision.modules.identity.models import User
from vision.modules.operations import service, settings_service
from vision.modules.operations.models import (
    Alert,
    AlertAction,
    AlertPriority,
    AlertStatus,
    AlertType,
    AuthorizationResult,
    Direction,
    EvidenceFile,
    IdentificationResult,
    Movement,
    MovementSource,
    RecognitionEvent,
    RetentionRun,
    ReviewStatus,
)
from vision.modules.persons.models import Person, PersonCategory, PersonPresence, PersonStatus
from vision.storage import files

router = APIRouter(prefix="/api", tags=["operations"])

OPEN_ALERT = (AlertStatus.open, AlertStatus.acknowledged, AlertStatus.in_progress)


def _live(col):
    """Los registros vencidos no se muestran aunque el mantenimiento del día aún no los haya borrado."""
    return col > clock.now()


# --- Movimientos ---------------------------------------------------------------------------------

class MovementOut(BaseModel):
    id: uuid.UUID
    person_id: uuid.UUID | None
    person_name: str | None
    category: str | None
    direction: Direction
    occurred_at: datetime
    access_point_id: uuid.UUID
    access_point_name: str
    camera_name: str | None
    identification_result: IdentificationResult
    authorization_result: AuthorizationResult
    authorization_reason: str | None
    source: MovementSource
    note: str | None
    evidence_id: uuid.UUID | None
    expires_at: datetime


def movements_query(*, person_id=None, access_point_id=None, direction=None, category=None, authorization=None,
                    identification=None, start: date | None = None, end: date | None = None, q: str | None = None):
    stmt = (
        select(Movement, Person, PersonCategory.name, AccessPoint.name, Camera.name)
        .outerjoin(Person, Person.id == Movement.person_id)
        .outerjoin(PersonCategory, PersonCategory.id == Person.category_id)
        .join(AccessPoint, AccessPoint.id == Movement.access_point_id)
        .outerjoin(Camera, Camera.id == Movement.camera_id)
        .where(_live(Movement.expires_at))
    )
    if person_id:
        stmt = stmt.where(Movement.person_id == person_id)
    if access_point_id:
        stmt = stmt.where(Movement.access_point_id == access_point_id)
    if direction:
        stmt = stmt.where(Movement.direction == direction)
    if category:
        stmt = stmt.where(PersonCategory.code == category)
    if authorization:
        stmt = stmt.where(Movement.authorization_result == authorization)
    if identification:
        stmt = stmt.where(Movement.identification_result == identification)
    if start or end:
        s, e = range_bounds(start or date(2000, 1, 1), end or today())
        stmt = stmt.where(Movement.occurred_at >= s, Movement.occurred_at < e)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(func.concat(Person.first_names, " ", Person.last_names).ilike(like),
                              Person.institutional_code.ilike(like)))
    return stmt


def movement_out(row) -> MovementOut:
    m, p, cat, point, cam = row
    return MovementOut(
        id=m.id, person_id=m.person_id, person_name=p.full_name if p else None, category=cat, direction=m.direction,
        occurred_at=m.occurred_at, access_point_id=m.access_point_id, access_point_name=point, camera_name=cam,
        identification_result=m.identification_result, authorization_result=m.authorization_result,
        authorization_reason=m.authorization_reason, source=m.source, note=m.note, evidence_id=m.evidence_id,
        expires_at=m.expires_at,
    )


@router.get("/movements", response_model=Page[MovementOut])
async def list_movements(
    person_id: uuid.UUID | None = None, access_point_id: uuid.UUID | None = None, direction: Direction | None = None,
    category: str | None = None, authorization: AuthorizationResult | None = None,
    identification: IdentificationResult | None = None, start: date | None = None, end: date | None = None,
    q: str | None = Query(default=None, max_length=100),
    page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
    ctx: Ctx = Depends(require("movements.view")), db: AsyncSession = Depends(get_db),
):
    stmt = movements_query(person_id=person_id, access_point_id=access_point_id, direction=direction, category=category,
                           authorization=authorization, identification=identification, start=start, end=end, q=q)
    rows, total = await paginate(db, stmt, page, page_size, [Movement.occurred_at.desc(), Movement.id])
    return Page(items=[movement_out(r) for r in rows], total=total, page=page, page_size=page_size)


class ManualMovementIn(BaseModel):
    person_id: uuid.UUID
    direction: Direction
    access_point_id: uuid.UUID
    occurred_at: datetime | None = None
    note: str = Field(min_length=3, max_length=500)


@router.post("/movements", response_model=MovementOut, status_code=201)
async def manual_movement(body: ManualMovementIn, ctx: Ctx = Depends(require("movements.manual")),
                          db: AsyncSession = Depends(get_db)):
    person = await db.get(Person, body.person_id)
    if person is None:
        raise HTTPException(422, {"field": "person_id", "message": "La persona no existe."})
    if await db.get(AccessPoint, body.access_point_id) is None:
        raise HTTPException(422, {"field": "access_point_id", "message": "El punto de acceso no existe."})
    at = body.occurred_at or clock.now()
    if at > clock.now() + timedelta(minutes=1):
        raise HTTPException(422, {"field": "occurred_at", "message": "La hora no puede estar en el futuro."})
    mv = await service.register_movement(
        db, person=person, direction=body.direction, access_point_id=body.access_point_id, occurred_at=at,
        identification=IdentificationResult.identified, source=MovementSource.manual, created_by=ctx.user.id,
        note=body.note.strip(), check_duplicates=True,
    )
    if mv is None:
        raise HTTPException(409, "Ya existe un movimiento igual de esta persona en este punto hace muy poco.")
    await audit.record(db, ctx.actor, "movements.manual", entity_type="movement", entity_id=mv.id,
                       details={"person": person.full_name, "direction": body.direction.value, "note": body.note})
    row = (await db.execute(movements_query().where(Movement.id == mv.id))).one()
    return movement_out(row)


# --- Evidencias ----------------------------------------------------------------------------------

@router.get("/evidence/{eid}")
async def evidence(eid: uuid.UUID, ctx: Ctx = Depends(require("recognition.view")), db: AsyncSession = Depends(get_db)):
    ev = await db.get(EvidenceFile, eid)
    if ev is None or ev.expires_at <= clock.now():
        raise HTTPException(404, "La evidencia no existe o ya venció.")
    try:
        data = files.read(ev.storage_key)
    except FileNotFoundError:
        raise HTTPException(404, "El archivo de evidencia ya no está disponible.") from None
    await audit.record(db, ctx.actor, "evidence.view", entity_type="evidence", entity_id=eid)
    return Response(data, media_type=ev.mime, headers={"Cache-Control": "private, max-age=60"})


# --- Reconocimiento -------------------------------------------------------------------------------

class RecognitionOut(BaseModel):
    id: uuid.UUID
    camera_name: str | None
    access_point_name: str | None
    first_seen_at: datetime
    last_seen_at: datetime
    candidate_person_id: uuid.UUID | None
    candidate_name: str | None
    similarity: float | None
    quality: float | None
    frames: int
    result: IdentificationResult
    person_status_at_event: PersonStatus | None
    crossed_line: bool
    direction: Direction | None
    evidence_id: uuid.UUID | None
    review_status: ReviewStatus


@router.get("/recognition-events", response_model=Page[RecognitionOut])
async def list_recognition(
    result: IdentificationResult | None = None, review: ReviewStatus | None = None, camera_id: uuid.UUID | None = None,
    start: date | None = None, end: date | None = None,
    page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
    ctx: Ctx = Depends(require("recognition.view")), db: AsyncSession = Depends(get_db),
):
    stmt = (select(RecognitionEvent, Person, Camera.name, AccessPoint.name)
            .outerjoin(Person, Person.id == RecognitionEvent.candidate_person_id)
            .outerjoin(Camera, Camera.id == RecognitionEvent.camera_id)
            .outerjoin(AccessPoint, AccessPoint.id == Camera.access_point_id)
            .where(_live(RecognitionEvent.expires_at)))
    if result:
        stmt = stmt.where(RecognitionEvent.result == result)
    if review:
        stmt = stmt.where(RecognitionEvent.review_status == review)
    if camera_id:
        stmt = stmt.where(RecognitionEvent.camera_id == camera_id)
    if start or end:
        s, e = range_bounds(start or date(2000, 1, 1), end or today())
        stmt = stmt.where(RecognitionEvent.last_seen_at >= s, RecognitionEvent.last_seen_at < e)
    rows, total = await paginate(db, stmt, page, page_size, [RecognitionEvent.last_seen_at.desc(), RecognitionEvent.id])
    items = [RecognitionOut(
        id=r.id, camera_name=cam, access_point_name=pt, first_seen_at=r.first_seen_at, last_seen_at=r.last_seen_at,
        candidate_person_id=r.candidate_person_id, candidate_name=p.full_name if p else None, similarity=r.similarity,
        quality=r.quality, frames=r.frames, result=r.result, person_status_at_event=r.person_status_at_event,
        crossed_line=r.crossed_line, direction=r.direction, evidence_id=r.evidence_id, review_status=r.review_status,
    ) for r, p, cam, pt in rows]
    return Page(items=items, total=total, page=page, page_size=page_size)


class ReviewIn(BaseModel):
    decision: str = Field(pattern="^(confirm|reject)$")
    person_id: uuid.UUID | None = None  # al confirmar: la persona correcta (por defecto, el candidato)
    comment: str | None = Field(default=None, max_length=500)


@router.post("/recognition-events/{eid}/review", response_model=dict)
async def review_event(eid: uuid.UUID, body: ReviewIn, ctx: Ctx = Depends(require("recognition.review")),
                       db: AsyncSession = Depends(get_db)):
    ev = await db.get(RecognitionEvent, eid)
    if ev is None or ev.expires_at <= clock.now():
        raise HTTPException(404, "El evento no existe o ya venció.")
    if ev.review_status != ReviewStatus.pending:
        raise HTTPException(409, "Este evento ya fue revisado.")
    ev.reviewed_by, ev.reviewed_at = ctx.user.id, clock.now()
    mv = (await db.execute(select(Movement).where(Movement.recognition_event_id == eid))).scalar_one_or_none()
    if body.decision == "confirm":
        pid = body.person_id or ev.candidate_person_id
        person = await db.get(Person, pid) if pid else None
        if person is None:
            raise HTTPException(422, {"field": "person_id", "message": "Elige la persona correcta."})
        ev.review_status, ev.candidate_person_id, ev.result = ReviewStatus.confirmed, person.id, IdentificationResult.identified
        if mv is not None:
            mv.person_id = person.id
            mv.identification_result = IdentificationResult.identified
            if mv.direction == Direction.entry:
                d = await service.evaluate_entry(db, person, mv.access_point_id, mv.occurred_at, IdentificationResult.identified)
                mv.authorization_result, mv.authorization_reason = d.result, f"{d.reason} (revisión manual)"
                if d.result == AuthorizationResult.authorized:
                    await service.update_presence(db, person.id, mv.direction, mv.occurred_at, mv.access_point_id)
            else:
                await service.update_presence(db, person.id, mv.direction, mv.occurred_at, mv.access_point_id)
    else:
        ev.review_status, ev.result = ReviewStatus.rejected, IdentificationResult.unknown
        if mv is not None:
            mv.person_id, mv.identification_result = None, IdentificationResult.unknown
            if mv.direction == Direction.entry:
                mv.authorization_result, mv.authorization_reason = AuthorizationResult.denied, "Coincidencia rechazada en revisión"
    # Cierra las alertas de revisión asociadas.
    for a in (await db.execute(select(Alert).where(Alert.recognition_event_id == eid, Alert.status.in_(OPEN_ALERT),
                                                   Alert.type.in_([AlertType.uncertain_match, AlertType.pending_review])))).scalars():
        a.status, a.resolved_at = AlertStatus.resolved, clock.now()
        db.add(AlertAction(alert_id=a.id, actor_id=ctx.user.id, actor_label=ctx.user.username, action="resolve",
                           comment=f"Revisión: {'confirmada' if body.decision == 'confirm' else 'rechazada'}"))
    await audit.record(db, ctx.actor, f"recognition.review_{body.decision}", entity_type="recognition_event",
                       entity_id=eid, details={"person_id": str(body.person_id or ev.candidate_person_id or ""),
                                               "comment": body.comment})
    return {"ok": True}


# --- Alertas --------------------------------------------------------------------------------------

class AlertOut(BaseModel):
    id: uuid.UUID
    number: int
    type: AlertType
    priority: AlertPriority
    status: AlertStatus
    description: str
    person_id: uuid.UUID | None
    person_name: str | None
    access_point_name: str | None
    camera_name: str | None
    recognition_event_id: uuid.UUID | None
    evidence_id: uuid.UUID | None
    assigned_to: uuid.UUID | None
    assigned_name: str | None
    created_at: datetime
    resolved_at: datetime | None


class AlertActionOut(BaseModel):
    actor_label: str
    action: str
    comment: str | None
    created_at: datetime


class AlertDetail(AlertOut):
    actions: list[AlertActionOut]


def _alerts_stmt():
    assignee = aliased(User)
    return (select(Alert, Person, AccessPoint.name, Camera.name, assignee.full_name)
            .outerjoin(Person, Person.id == Alert.person_id)
            .outerjoin(AccessPoint, AccessPoint.id == Alert.access_point_id)
            .outerjoin(Camera, Camera.id == Alert.camera_id)
            .outerjoin(assignee, assignee.id == Alert.assigned_to)
            .where(_live(Alert.expires_at)))


def _alert_out(row, cls=AlertOut, **extra):
    a, p, pt, cam, who = row
    return cls(id=a.id, number=a.number, type=a.type, priority=a.priority, status=a.status, description=a.description,
               person_id=a.person_id, person_name=p.full_name if p else None, access_point_name=pt, camera_name=cam,
               recognition_event_id=a.recognition_event_id, evidence_id=a.evidence_id, assigned_to=a.assigned_to,
               assigned_name=who, created_at=a.created_at, resolved_at=a.resolved_at, **extra)


@router.get("/alerts", response_model=Page[AlertOut])
async def list_alerts(
    state: str | None = Query(default=None, pattern="^(pending|closed)$"), status_: AlertStatus | None = Query(None, alias="status"),
    type_: AlertType | None = Query(None, alias="type"), priority: AlertPriority | None = None, mine: bool = False,
    start: date | None = None, end: date | None = None,
    page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
    ctx: Ctx = Depends(require("alerts.view")), db: AsyncSession = Depends(get_db),
):
    stmt = _alerts_stmt()
    if state == "pending":
        stmt = stmt.where(Alert.status.in_(OPEN_ALERT))
    elif state == "closed":
        stmt = stmt.where(~Alert.status.in_(OPEN_ALERT))
    if status_:
        stmt = stmt.where(Alert.status == status_)
    if type_:
        stmt = stmt.where(Alert.type == type_)
    if priority:
        stmt = stmt.where(Alert.priority == priority)
    if mine:
        stmt = stmt.where(Alert.assigned_to == ctx.user.id)
    if start or end:
        s, e = range_bounds(start or date(2000, 1, 1), end or today())
        stmt = stmt.where(Alert.created_at >= s, Alert.created_at < e)
    prio = case({AlertPriority.critical: 0, AlertPriority.high: 1, AlertPriority.medium: 2, AlertPriority.low: 3},
                value=Alert.priority)
    rows, total = await paginate(db, stmt, page, page_size, [prio, Alert.created_at.desc(), Alert.id])
    return Page(items=[_alert_out(r) for r in rows], total=total, page=page, page_size=page_size)


async def _alert_detail(db: AsyncSession, aid: uuid.UUID) -> AlertDetail:
    row = (await db.execute(_alerts_stmt().where(Alert.id == aid).execution_options(populate_existing=True))).one_or_none()
    if row is None:
        raise HTTPException(404, "La alerta no existe o ya venció.")
    acts = (await db.execute(select(AlertAction).where(AlertAction.alert_id == aid).order_by(AlertAction.created_at))).scalars()
    return _alert_out(row, AlertDetail, actions=[AlertActionOut(actor_label=x.actor_label, action=x.action,
                                                                comment=x.comment, created_at=x.created_at) for x in acts])


@router.get("/alerts/{aid}", response_model=AlertDetail)
async def get_alert(aid: uuid.UUID, ctx: Ctx = Depends(require("alerts.view")), db: AsyncSession = Depends(get_db)):
    return await _alert_detail(db, aid)


class AlertActionIn(BaseModel):
    action: str = Field(pattern="^(acknowledge|start|assign|comment|resolve|dismiss|reopen)$")
    comment: str | None = Field(default=None, max_length=1000)
    assigned_to: uuid.UUID | None = None


TRANSITIONS = {
    "acknowledge": ({AlertStatus.open}, AlertStatus.acknowledged),
    "start": ({AlertStatus.open, AlertStatus.acknowledged}, AlertStatus.in_progress),
    "resolve": (set(OPEN_ALERT), AlertStatus.resolved),
    "dismiss": (set(OPEN_ALERT), AlertStatus.dismissed),
    "reopen": ({AlertStatus.resolved, AlertStatus.dismissed}, AlertStatus.open),
}


@router.post("/alerts/{aid}/actions", response_model=AlertDetail)
async def alert_action(aid: uuid.UUID, body: AlertActionIn, ctx: Ctx = Depends(require("alerts.manage")),
                       db: AsyncSession = Depends(get_db)):
    a = await db.get(Alert, aid)
    if a is None or a.expires_at <= clock.now():
        raise HTTPException(404, "La alerta no existe o ya venció.")
    comment = (body.comment or "").strip() or None
    if body.action in ("resolve", "dismiss", "comment") and not comment:
        raise HTTPException(422, {"field": "comment", "message": "Escribe un comentario."})
    if body.action == "assign":
        target = await db.get(User, body.assigned_to) if body.assigned_to else None
        if body.assigned_to and (target is None or target.deleted_at is not None):
            raise HTTPException(422, {"field": "assigned_to", "message": "El usuario no existe."})
        a.assigned_to = body.assigned_to
        comment = comment or (f"Asignada a {target.full_name}" if target else "Sin responsable")
    elif body.action in TRANSITIONS:
        allowed, new = TRANSITIONS[body.action]
        if a.status not in allowed:
            raise HTTPException(409, "La alerta no admite esa acción en su estado actual.")
        a.status = new
        a.resolved_at = clock.now() if new in (AlertStatus.resolved, AlertStatus.dismissed) else None
        if body.action in ("acknowledge", "start") and a.assigned_to is None:
            a.assigned_to = ctx.user.id
    db.add(AlertAction(alert_id=aid, actor_id=ctx.user.id, actor_label=ctx.user.full_name, action=body.action,
                       comment=comment))
    await db.flush()
    await service.notify(db, "alert_update", id=str(aid), status=a.status.value)
    await audit.record(db, ctx.actor, f"alerts.{body.action}", entity_type="alert", entity_id=aid)
    return await _alert_detail(db, aid)


@router.get("/alerts-assignees")
async def assignees(ctx: Ctx = Depends(require("alerts.manage")), db: AsyncSession = Depends(get_db)) -> list[dict]:
    rows = (await db.execute(select(User).where(User.deleted_at.is_(None), User.status == "active")
                             .order_by(User.full_name))).scalars()
    return [{"id": str(u.id), "name": u.full_name} for u in rows]


# --- Dashboard ------------------------------------------------------------------------------------

@router.get("/dashboard")
async def dashboard(ctx: Ctx = Depends(require("dashboard.view")), db: AsyncSession = Depends(get_db)) -> dict:
    now = clock.now()
    t0, t1 = day_bounds(today())
    by_cat = dict((await db.execute(
        select(PersonCategory.code, func.count()).join(Person, Person.category_id == PersonCategory.id)
        .where(Person.status == PersonStatus.active).group_by(PersonCategory.code))).all())
    total_persons = (await db.execute(select(func.count()).select_from(Person))).scalar_one()
    counts = dict((await db.execute(
        select(Movement.direction, func.count()).where(Movement.occurred_at >= t0, Movement.occurred_at < t1,
                                                       _live(Movement.expires_at),
                                                       Movement.authorization_result != AuthorizationResult.denied)
        .group_by(Movement.direction))).all())
    inside = (await db.execute(select(func.count()).select_from(PersonPresence).where(PersonPresence.inside))).scalar_one()
    pending = (await db.execute(select(func.count()).select_from(Alert).where(Alert.status.in_(OPEN_ALERT),
                                                                            _live(Alert.expires_at)))).scalar_one()
    cams = dict((await db.execute(select(Camera.status, func.count()).where(Camera.is_enabled).group_by(Camera.status))).all())
    to_review = (await db.execute(select(func.count()).select_from(RecognitionEvent).where(
        RecognitionEvent.review_status == ReviewStatus.pending, _live(RecognitionEvent.expires_at)))).scalar_one()

    # Por hora (hoy) y por día (7 días), en hora local.
    local_hour = func.extract("hour", func.timezone(literal_column(f"'{tz()}'"), Movement.occurred_at))
    hourly = {(int(h), d): n for h, d, n in (await db.execute(
        select(local_hour, Movement.direction, func.count())
        .where(Movement.occurred_at >= t0, Movement.occurred_at < t1, _live(Movement.expires_at))
        .group_by(local_hour, Movement.direction))).all()}
    d0 = day_bounds(today() - timedelta(days=6))[0]
    local_day = func.date(func.timezone(literal_column(f"'{tz()}'"), Movement.occurred_at))
    daily = {(d, dr): n for d, dr, n in (await db.execute(
        select(local_day, Movement.direction, func.count())
        .where(Movement.occurred_at >= d0, Movement.occurred_at < t1, _live(Movement.expires_at))
        .group_by(local_day, Movement.direction))).all()}

    recent_rows = (await db.execute(movements_query().order_by(Movement.occurred_at.desc()).limit(8))).all()
    can_movements = "movements.view" in ctx.permissions
    return {
        "generated_at": now,
        "persons_total": total_persons,
        "residents_active": by_cat.get("resident", 0),
        "staff_active": by_cat.get("staff", 0),
        "visitors": by_cat.get("visitor", 0),
        "entries_today": counts.get(Direction.entry, 0),
        "exits_today": counts.get(Direction.exit, 0),
        "inside": inside,
        "alerts_pending": pending,
        "reviews_pending": to_review,
        "cameras_online": cams.get(CameraStatus.online, 0),
        "cameras_offline": cams.get(CameraStatus.offline, 0) + cams.get(CameraStatus.degraded, 0) + cams.get(CameraStatus.unknown, 0),
        "hourly": [{"hour": h, "in": hourly.get((h, Direction.entry), 0), "out": hourly.get((h, Direction.exit), 0)}
                   for h in range(24)],
        "daily": [{"date": (today() - timedelta(days=6 - i)).isoformat(),
                   "in": daily.get((today() - timedelta(days=6 - i), Direction.entry), 0),
                   "out": daily.get((today() - timedelta(days=6 - i), Direction.exit), 0)} for i in range(7)],
        "recent": [movement_out(r).model_dump() for r in recent_rows] if can_movements else [],
    }


# --- Configuración y mantenimiento ----------------------------------------------------------------

@router.get("/settings")
async def get_settings_(ctx: Ctx = Depends(require("settings.view")), db: AsyncSession = Depends(get_db)) -> list[dict]:
    values = await settings_service.get_all(db)
    return [{"key": k, "value": values[k], "default": s.default, "min": s.minimum, "max": s.maximum, "label": s.label,
             "help": s.help, "unit": s.unit, "integer": isinstance(s.default, int)} for k, s in settings_service.SPECS.items()]


@router.put("/settings")
async def put_settings(body: dict[str, float], ctx: Ctx = Depends(require("settings.manage")),
                       db: AsyncSession = Depends(get_db)) -> list[dict]:
    try:
        changes = await settings_service.update(db, body, ctx.user.id)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    if changes:
        await service.notify(db, "settings")
        await audit.record(db, ctx.actor, "settings.update", details={k: {"from": a, "to": b} for k, (a, b) in changes.items()})
    return await get_settings_(ctx, db)


@router.get("/maintenance/runs")
async def retention_runs(ctx: Ctx = Depends(require("maintenance.view")), db: AsyncSession = Depends(get_db)) -> list[dict]:
    rows = (await db.execute(select(RetentionRun).order_by(RetentionRun.started_at.desc()).limit(30))).scalars()
    return [{"id": str(r.id), "started_at": r.started_at, "finished_at": r.finished_at, "status": r.status,
             "cutoff_at": r.cutoff_at, "counts": r.counts, "files_deleted": r.files_deleted, "errors": r.errors}
            for r in rows]


# --- Auditoría -------------------------------------------------------------------------------------

class AuditOut(BaseModel):
    id: int
    occurred_at: datetime
    actor_label: str | None
    action: str
    entity_type: str | None
    entity_id: str | None
    ip: str | None
    details: dict


def audit_query(action: str | None, actor: str | None, start: date | None, end: date | None):
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action.strip()}%"))
    if actor:
        stmt = stmt.where(AuditLog.actor_label.ilike(f"%{actor.strip()}%"))
    if start or end:
        s, e = range_bounds(start or date(2000, 1, 1), end or today())
        stmt = stmt.where(AuditLog.occurred_at >= s, AuditLog.occurred_at < e)
    return stmt


@router.get("/audit", response_model=Page[AuditOut])
async def list_audit(action: str | None = Query(None, max_length=64), actor: str | None = Query(None, max_length=100),
                     start: date | None = None, end: date | None = None,
                     page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                     ctx: Ctx = Depends(require("audit.view")), db: AsyncSession = Depends(get_db)):
    rows, total = await paginate(db, audit_query(action, actor, start, end), page, page_size, [AuditLog.id.desc()])
    return Page(items=[AuditOut(id=r.id, occurred_at=r.occurred_at, actor_label=r.actor_label, action=r.action,
                                entity_type=r.entity_type, entity_id=r.entity_id, ip=str(r.ip) if r.ip else None,
                                details=r.details) for (r,) in rows], total=total, page=page, page_size=page_size)


@router.post("/audit/verify")
async def verify_audit(ctx: Ctx = Depends(require("audit.view")), db: AsyncSession = Depends(get_db)) -> dict:
    ok, bad = await audit.verify_chain(db)
    total = (await db.execute(select(func.count()).select_from(AuditLog))).scalar_one()
    await audit.record(db, ctx.actor, "audit.verify", details={"ok": ok, "first_invalid": bad})
    return {"ok": ok, "first_invalid_id": bad, "rows": total}


