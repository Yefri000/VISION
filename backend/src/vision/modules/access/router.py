"""Puntos de acceso, cámaras (configuración, prueba, transmisión) y visitantes con sus autorizaciones."""

import asyncio
import re
import uuid
from datetime import datetime, time
from typing import Literal
from urllib.parse import urlsplit

import cv2
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from vision.audit import service as audit
from vision.auth.deps import Ctx, require
from vision.core import clock, crypto
from vision.core.pagination import Page, paginate
from vision.db.session import get_db
from vision.modules.access.models import (
    AccessPoint,
    AccessPointType,
    Camera,
    CameraKind,
    CameraStatus,
    VisitAuthorization,
    VisitStatus,
)
from vision.modules.operations.models import Movement
from vision.modules.operations.service import notify
from vision.modules.persons import router as persons_api
from vision.modules.persons.models import DocumentType, Person, PersonCategory
from vision.storage import files

router = APIRouter(prefix="/api", tags=["access"])


# --- Puntos de acceso -----------------------------------------------------------------------------

class AccessPointIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=2, max_length=120)
    location: str = Field(default="", max_length=200)
    type: AccessPointType = AccessPointType.pedestrian
    is_active: bool = True
    dedupe_seconds: int | None = Field(default=None, ge=5, le=3600)


class AccessPointOut(AccessPointIn):
    id: uuid.UUID
    cameras: int


@router.get("/access-points", response_model=list[AccessPointOut])
async def list_points(ctx: Ctx = Depends(require("cameras.view")), db: AsyncSession = Depends(get_db)):
    cams = dict((await db.execute(select(Camera.access_point_id, func.count()).group_by(Camera.access_point_id))).all())
    rows = (await db.execute(select(AccessPoint).order_by(AccessPoint.name))).scalars()
    return [AccessPointOut(id=p.id, code=p.code, name=p.name, location=p.location, type=p.type, is_active=p.is_active,
                           dedupe_seconds=p.dedupe_seconds, cameras=cams.get(p.id, 0)) for p in rows]


@router.get("/access-points/options")
async def point_options(ctx: Ctx = Depends(require("movements.view")), db: AsyncSession = Depends(get_db)) -> list[dict]:
    """Lista mínima para filtros y formularios de otros módulos."""
    rows = (await db.execute(select(AccessPoint).order_by(AccessPoint.name))).scalars()
    return [{"id": str(p.id), "name": p.name, "is_active": p.is_active} for p in rows]


@router.post("/access-points", response_model=AccessPointOut, status_code=201)
async def create_point(body: AccessPointIn, ctx: Ctx = Depends(require("cameras.manage")),
                       db: AsyncSession = Depends(get_db)):
    if (await db.execute(select(AccessPoint.id).where(AccessPoint.code == body.code.strip()))).first():
        raise HTTPException(409, {"field": "code", "message": "Ya existe un punto con ese código."})
    p = AccessPoint(**{**body.model_dump(), "code": body.code.strip(), "name": body.name.strip()})
    db.add(p)
    await db.flush()
    await audit.record(db, ctx.actor, "access_points.create", entity_type="access_point", entity_id=p.id,
                       details={"code": p.code})
    return AccessPointOut(id=p.id, cameras=0, **body.model_dump())


@router.patch("/access-points/{pid}", response_model=AccessPointOut)
async def update_point(pid: uuid.UUID, body: AccessPointIn, ctx: Ctx = Depends(require("cameras.manage")),
                       db: AsyncSession = Depends(get_db)):
    p = await db.get(AccessPoint, pid)
    if p is None:
        raise HTTPException(404, "El punto de acceso no existe.")
    if (await db.execute(select(AccessPoint.id).where(AccessPoint.code == body.code.strip(), AccessPoint.id != pid))).first():
        raise HTTPException(409, {"field": "code", "message": "Ya existe un punto con ese código."})
    for k, v in body.model_dump().items():
        setattr(p, k, v.strip() if isinstance(v, str) and k in ("code", "name") else v)
    await audit.record(db, ctx.actor, "access_points.update", entity_type="access_point", entity_id=pid)
    n = (await db.execute(select(func.count()).select_from(Camera).where(Camera.access_point_id == pid))).scalar_one()
    return AccessPointOut(id=p.id, cameras=n, **body.model_dump())


@router.delete("/access-points/{pid}", status_code=204)
async def delete_point(pid: uuid.UUID, ctx: Ctx = Depends(require("cameras.manage")),
                       db: AsyncSession = Depends(get_db)) -> None:
    """Solo se elimina un punto sin cámaras ni movimientos. Con historial, se desactiva: los movimientos se
    depuran a los tres meses y entonces ya puede eliminarse."""
    p = await db.get(AccessPoint, pid)
    if p is None:
        raise HTTPException(404, "El punto de acceso no existe.")
    n_cams = (await db.execute(select(func.count()).select_from(Camera).where(Camera.access_point_id == pid))).scalar_one()
    if n_cams:
        raise HTTPException(409, f"El punto tiene {n_cams} {'cámara' if n_cams == 1 else 'cámaras'}: "
                                 "elimínalas o asígnalas a otro punto primero.")
    n_mov = (await db.execute(select(func.count()).select_from(Movement).where(Movement.access_point_id == pid))).scalar_one()
    if n_mov:
        raise HTTPException(409, f"El punto tiene {n_mov} movimientos registrados en los últimos tres meses. "
                                 "Desactívalo en su lugar; podrás eliminarlo cuando se depuren.")
    await db.execute(update(VisitAuthorization).where(VisitAuthorization.access_point_ids.contains([pid]))
                     .values(access_point_ids=func.array_remove(VisitAuthorization.access_point_ids, pid)))
    details = {"code": p.code, "name": p.name}
    await db.delete(p)
    await db.flush()
    await audit.record(db, ctx.actor, "access_points.delete", entity_type="access_point", entity_id=pid, details=details)


# --- Cámaras ----------------------------------------------------------------------------------------

class Line(BaseModel):
    a: tuple[float, float]
    b: tuple[float, float]
    entry: str = Field(pattern="^(left|right)$")

    @model_validator(mode="after")
    def _range(self):
        for x in (*self.a, *self.b):
            if not 0 <= x <= 1:
                raise ValueError("Los puntos de la línea deben estar dentro de la imagen.")
        if self.a == self.b:
            raise ValueError("La línea necesita dos puntos distintos.")
        return self


class CameraIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    access_point_id: uuid.UUID
    kind: CameraKind
    source: str | None = Field(default=None, max_length=500)  # obligatorio al crear
    location: str = Field(default="", max_length=200)
    crossing_line: Line = Line(a=(0.0, 0.55), b=(1.0, 0.55), entry="left")
    processing_fps: int = Field(default=8, ge=1, le=30)
    trigger_mode: Literal["line", "detection"] = "line"
    is_enabled: bool = True

    @field_validator("source")
    @classmethod
    def _src(cls, v: str | None) -> str | None:
        return v.strip() if v else None


class CameraOut(BaseModel):
    id: uuid.UUID
    name: str
    access_point_id: uuid.UUID
    access_point_name: str
    kind: CameraKind
    source_display: str
    location: str
    crossing_line: Line
    processing_fps: int
    trigger_mode: str
    is_enabled: bool
    status: CameraStatus
    last_seen_at: datetime | None
    last_error: str | None


def _src_ctx(cid: uuid.UUID) -> str:
    return f"cameras.source:{cid}"


def validate_source(kind: CameraKind, source: str) -> None:
    if kind == CameraKind.rtsp and not re.match(r"^(rtsps?|https?)://", source, re.IGNORECASE):
        raise HTTPException(422, {"field": "source", "message": "Usa una dirección rtsp:// o http(s)://."})
    if kind == CameraKind.usb and not source.isdigit():
        raise HTTPException(422, {"field": "source", "message": "Indica el número de la cámara USB (0, 1, …)."})
    if kind == CameraKind.file:
        from pathlib import Path

        if not Path(source).is_file():
            raise HTTPException(422, {"field": "source", "message": "El archivo de video no existe en el servidor."})


async def ensure_usb_free(db: AsyncSession, kind: CameraKind, source: str, exclude: uuid.UUID | None) -> None:
    """Una webcam solo la puede abrir un proceso: dos cámaras con el mismo índice USB se bloquean entre sí."""
    if kind != CameraKind.usb:
        return
    for c in (await db.execute(select(Camera).where(Camera.kind == CameraKind.usb))).scalars():
        if c.id != exclude and crypto.decrypt(c.source_enc, context=_src_ctx(c.id)) == source:
            raise HTTPException(409, {"field": "source", "message": f"La cámara USB {source} ya está registrada como "
                                                                    f"«{c.name}». Usa otro número o edita esa cámara."})


def display_source(kind: CameraKind, source: str) -> str:
    """Nunca devuelve credenciales: rtsp://usuario:clave@host -> rtsp://host…"""
    if kind == CameraKind.rtsp:
        parts = urlsplit(source)
        host = parts.hostname or ""
        port = f":{parts.port}" if parts.port else ""
        return f"{parts.scheme}://{host}{port}{parts.path or ''}"
    if kind == CameraKind.usb:
        return f"Cámara USB {source}"
    return source.replace("\\", "/").split("/")[-1]


def camera_out(c: Camera) -> CameraOut:
    source = crypto.decrypt(c.source_enc, context=_src_ctx(c.id))
    return CameraOut(
        id=c.id, name=c.name, access_point_id=c.access_point_id, access_point_name=c.access_point.name, kind=c.kind,
        source_display=display_source(c.kind, source), location=c.location, crossing_line=Line(**c.crossing_line),
        processing_fps=c.processing_fps, trigger_mode=c.trigger_mode, is_enabled=c.is_enabled,
        status=CameraStatus.disabled if not c.is_enabled else c.status,
        last_seen_at=c.last_seen_at, last_error=c.last_error,
    )


async def _cam(db: AsyncSession, cid: uuid.UUID) -> Camera:
    c = (await db.execute(select(Camera).where(Camera.id == cid).execution_options(populate_existing=True))).scalar_one_or_none()
    if c is None:
        raise HTTPException(404, "La cámara no existe.")
    return c


@router.get("/cameras", response_model=list[CameraOut])
async def list_cameras(ctx: Ctx = Depends(require("cameras.view")), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Camera).order_by(Camera.name))).scalars()
    return [camera_out(c) for c in rows]


@router.post("/cameras", response_model=CameraOut, status_code=201)
async def create_camera(body: CameraIn, ctx: Ctx = Depends(require("cameras.manage")), db: AsyncSession = Depends(get_db)):
    if not body.source:
        raise HTTPException(422, {"field": "source", "message": "Indica la dirección de transmisión."})
    if await db.get(AccessPoint, body.access_point_id) is None:
        raise HTTPException(422, {"field": "access_point_id", "message": "El punto de acceso no existe."})
    validate_source(body.kind, body.source)
    await ensure_usb_free(db, body.kind, body.source, None)
    cid = uuid.uuid4()
    c = Camera(id=cid, name=body.name.strip(), access_point_id=body.access_point_id, kind=body.kind,
               source_enc=crypto.encrypt(body.source, context=_src_ctx(cid)), location=body.location,
               crossing_line=body.crossing_line.model_dump(), processing_fps=body.processing_fps,
               trigger_mode=body.trigger_mode, is_enabled=body.is_enabled)
    db.add(c)
    await db.flush()
    await notify(db, "camera_config", id=str(cid))
    await audit.record(db, ctx.actor, "cameras.create", entity_type="camera", entity_id=cid,
                       details={"name": c.name, "kind": c.kind.value})
    return camera_out(await _cam(db, cid))


@router.patch("/cameras/{cid}", response_model=CameraOut)
async def update_camera(cid: uuid.UUID, body: CameraIn, ctx: Ctx = Depends(require("cameras.manage")),
                        db: AsyncSession = Depends(get_db)):
    c = await _cam(db, cid)
    if await db.get(AccessPoint, body.access_point_id) is None:
        raise HTTPException(422, {"field": "access_point_id", "message": "El punto de acceso no existe."})
    if body.source:
        validate_source(body.kind, body.source)
        await ensure_usb_free(db, body.kind, body.source, cid)
        c.source_enc = crypto.encrypt(body.source, context=_src_ctx(cid))
    elif body.kind != c.kind:
        raise HTTPException(422, {"field": "source", "message": "Al cambiar el tipo, indica la nueva dirección."})
    c.name, c.access_point_id, c.kind, c.location = body.name.strip(), body.access_point_id, body.kind, body.location
    c.crossing_line, c.processing_fps = body.crossing_line.model_dump(), body.processing_fps
    c.trigger_mode = body.trigger_mode
    if c.is_enabled != body.is_enabled:
        c.is_enabled = body.is_enabled
        c.status = CameraStatus.unknown if body.is_enabled else CameraStatus.disabled
    await db.flush()
    await notify(db, "camera_config", id=str(cid))
    await audit.record(db, ctx.actor, "cameras.update", entity_type="camera", entity_id=cid,
                       details={"source_changed": bool(body.source), "enabled": body.is_enabled})
    return camera_out(await _cam(db, cid))


def _probe(kind: CameraKind, source: str) -> tuple[bool, str, bytes | None]:
    cap = cv2.VideoCapture(int(source), cv2.CAP_DSHOW) if kind == CameraKind.usb and hasattr(cv2, "CAP_DSHOW") \
        else cv2.VideoCapture(int(source) if kind == CameraKind.usb else source)
    try:
        if not cap.isOpened():
            return False, "No se pudo abrir la fuente de video.", None
        ok, frame = cap.read()
        if not ok or frame is None:
            return False, "La fuente se abrió pero no entregó imágenes.", None
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return True, f"Conexión correcta ({frame.shape[1]}×{frame.shape[0]}).", buf.tobytes()
    finally:
        cap.release()


@router.post("/cameras/{cid}/test")
async def test_camera(cid: uuid.UUID, ctx: Ctx = Depends(require("cameras.manage")), db: AsyncSession = Depends(get_db)):
    c = await _cam(db, cid)
    source = crypto.decrypt(c.source_enc, context=_src_ctx(cid))
    live = files.live_dir() / f"{cid}.jpg"
    if c.kind == CameraKind.usb and live.exists() and (clock.now().timestamp() - live.stat().st_mtime) < 5:
        return {"ok": True, "message": "La cámara está transmitiendo al servicio de visión."}
    try:
        ok, msg, _ = await asyncio.wait_for(run_in_threadpool(_probe, c.kind, source), timeout=12)
    except TimeoutError:
        ok, msg = False, "La cámara no respondió en 12 segundos."
    await audit.record(db, ctx.actor, "cameras.test", entity_type="camera", entity_id=cid, details={"ok": ok})
    return {"ok": ok, "message": msg}


@router.delete("/cameras/{cid}", status_code=204)
async def delete_camera(cid: uuid.UUID, ctx: Ctx = Depends(require("cameras.manage")),
                        db: AsyncSession = Depends(get_db)) -> None:
    """Los eventos, movimientos y alertas de la cámara se conservan sin cámara asociada."""
    c = await _cam(db, cid)
    details = {"name": c.name, "kind": c.kind.value}
    await db.delete(c)
    await db.flush()
    await notify(db, "camera_config", id=str(cid))
    await audit.record(db, ctx.actor, "cameras.delete", entity_type="camera", entity_id=cid, details=details)
    for suffix in (".jpg", ".raw.jpg"):
        (files.live_dir() / f"{cid}{suffix}").unlink(missing_ok=True)


@router.get("/cameras/{cid}/snapshot")
async def snapshot(cid: uuid.UUID, ctx: Ctx = Depends(require("cameras.view")), db: AsyncSession = Depends(get_db)):
    await _cam(db, cid)
    p = files.live_dir() / f"{cid}.raw.jpg"
    if not p.exists():
        raise HTTPException(404, "Aún no hay imagen de esta cámara. Verifica que el servicio de visión esté en marcha.")
    return Response(p.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/cameras/{cid}/stream")
async def stream(cid: uuid.UUID, request: Request, ctx: Ctx = Depends(require("monitoring.view")),
                 db: AsyncSession = Depends(get_db)):
    """Transmisión MJPEG de la imagen anotada que publica el servicio de visión."""
    await _cam(db, cid)
    path = files.live_dir() / f"{cid}.jpg"
    boundary = "visionframe"

    async def frames():
        last = 0.0
        idle = 0
        while not await request.is_disconnected():
            try:
                mtime = path.stat().st_mtime
            except FileNotFoundError:
                mtime = 0
            if mtime and mtime != last:
                last, idle = mtime, 0
                try:
                    data = path.read_bytes()
                except OSError:
                    data = b""
                if data:
                    yield (f"--{boundary}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(data)}\r\n\r\n").encode() + data + b"\r\n"
            else:
                idle += 1
                if idle > 600:  # ~60 s sin imágenes
                    break
            await asyncio.sleep(0.1)

    return StreamingResponse(frames(), media_type=f"multipart/x-mixed-replace; boundary={boundary}",
                             headers={"Cache-Control": "no-store"})


# --- Visitantes y autorizaciones ----------------------------------------------------------------------

class VisitorIn(BaseModel):
    first_names: str = Field(min_length=1, max_length=100)
    last_names: str = Field(min_length=1, max_length=100)
    document_type: DocumentType
    document_number: str = Field(min_length=3, max_length=30)
    notes: str | None = Field(default=None, max_length=1000)


class AuthorizationIn(BaseModel):
    visitor_person_id: uuid.UUID
    host_person_id: uuid.UUID | None = None
    reason: str = Field(min_length=3, max_length=500)
    valid_from: datetime
    valid_until: datetime
    daily_start: time | None = None
    daily_end: time | None = None
    weekdays: list[int] | None = None
    access_point_ids: list[uuid.UUID] = []

    @model_validator(mode="after")
    def _check(self):
        if self.valid_until <= self.valid_from:
            raise ValueError("La vigencia debe terminar después de empezar.")
        if (self.daily_start is None) != (self.daily_end is None):
            raise ValueError("Indica hora de inicio y de fin, o ninguna.")
        if self.daily_start and self.daily_end and self.daily_end <= self.daily_start:
            raise ValueError("La hora de fin debe ser posterior a la de inicio.")
        if self.weekdays and not all(1 <= d <= 7 for d in self.weekdays):
            raise ValueError("Días de la semana no válidos.")
        return self


class AuthorizationOut(BaseModel):
    id: uuid.UUID
    visitor_person_id: uuid.UUID
    visitor_name: str
    host_person_id: uuid.UUID | None
    host_name: str | None
    reason: str
    valid_from: datetime
    valid_until: datetime
    daily_start: time | None
    daily_end: time | None
    weekdays: list[int] | None
    access_point_ids: list[uuid.UUID]
    status: str  # active | revoked | expired | scheduled
    revoke_reason: str | None
    created_at: datetime


def _auth_status(a: VisitAuthorization) -> str:
    now = clock.now()
    if a.status == VisitStatus.revoked:
        return "revoked"
    if a.valid_until <= now:
        return "expired"
    if a.valid_from > now:
        return "scheduled"
    return "active"


async def _auth_outs(db: AsyncSession, rows: list[VisitAuthorization]) -> list[AuthorizationOut]:
    ids = {a.visitor_person_id for a in rows} | {a.host_person_id for a in rows if a.host_person_id}
    names = {p.id: p.full_name for p in (await db.execute(select(Person).where(Person.id.in_(ids)))).scalars()} if ids else {}
    return [AuthorizationOut(
        id=a.id, visitor_person_id=a.visitor_person_id, visitor_name=names.get(a.visitor_person_id, "—"),
        host_person_id=a.host_person_id, host_name=names.get(a.host_person_id) if a.host_person_id else None,
        reason=a.reason, valid_from=a.valid_from, valid_until=a.valid_until, daily_start=a.daily_start,
        daily_end=a.daily_end, weekdays=a.weekdays, access_point_ids=a.access_point_ids or [],
        status=_auth_status(a), revoke_reason=a.revoke_reason, created_at=a.created_at,
    ) for a in rows]


@router.post("/visitors", response_model=persons_api.PersonOut, status_code=201)
async def create_visitor(body: VisitorIn, ctx: Ctx = Depends(require("visitors.manage")),
                         db: AsyncSession = Depends(get_db)):
    cat = (await db.execute(select(PersonCategory).where(PersonCategory.is_visitor))).scalars().first()
    if cat is None:
        raise HTTPException(500, "No existe la categoría de visitantes. Ejecuta `vision seed`.")
    doc = "".join(body.document_number.split()).upper()
    doc_hash = crypto.lookup_hash("doc", doc)
    existing = (await db.execute(select(Person).where(Person.document_type == body.document_type,
                                                      Person.document_hash == doc_hash))).scalar_one_or_none()
    if existing:
        raise HTTPException(409, {"field": "document_number",
                                  "message": f"Ya está registrada como {existing.category.name.lower()}: {existing.full_name}.",
                                  "person_id": str(existing.id)})
    body_in = persons_api.PersonIn(first_names=body.first_names, last_names=body.last_names,
                                   document_type=body.document_type, document_number=doc, category_id=cat.id,
                                   notes=body.notes)
    return await persons_api.create_person(body_in, ctx, db)


@router.get("/visitors", response_model=Page[persons_api.PersonOut])
async def list_visitors(q: str | None = Query(default=None, max_length=100), page: int = Query(1, ge=1),
                        page_size: int = Query(20, ge=1, le=100), ctx: Ctx = Depends(require("visitors.view")),
                        db: AsyncSession = Depends(get_db)):
    return await persons_api.list_persons(q=q, category="visitor", status_=None, unit_id=None, group_id=None,
                                          academic_year=None, inside=None, page=page, page_size=page_size, ctx=ctx, db=db)


@router.post("/visitors/{pid}/photo", response_model=persons_api.PhotoOut, status_code=201)
async def visitor_photo(pid: uuid.UUID, file: UploadFile = File(...), ctx: Ctx = Depends(require("visitors.manage")),
                        db: AsyncSession = Depends(get_db)):
    p = await db.get(Person, pid)
    if p is None or not p.category.is_visitor:
        raise HTTPException(404, "El visitante no existe.")
    return await persons_api.upload_photo(pid, file, ctx, db)


@router.get("/visit-authorizations", response_model=Page[AuthorizationOut])
async def list_authorizations(
    visitor_person_id: uuid.UUID | None = None,
    state: str | None = Query(default=None, pattern="^(active|revoked|expired|scheduled)$"),
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    ctx: Ctx = Depends(require("visitors.view")), db: AsyncSession = Depends(get_db),
):
    now = clock.now()
    stmt = select(VisitAuthorization)
    if visitor_person_id:
        stmt = stmt.where(VisitAuthorization.visitor_person_id == visitor_person_id)
    if state == "revoked":
        stmt = stmt.where(VisitAuthorization.status == VisitStatus.revoked)
    elif state == "expired":
        stmt = stmt.where(VisitAuthorization.status == VisitStatus.active, VisitAuthorization.valid_until <= now)
    elif state == "scheduled":
        stmt = stmt.where(VisitAuthorization.status == VisitStatus.active, VisitAuthorization.valid_from > now)
    elif state == "active":
        stmt = stmt.where(VisitAuthorization.status == VisitStatus.active, VisitAuthorization.valid_from <= now,
                          VisitAuthorization.valid_until > now)
    rows, total = await paginate(db, stmt, page, page_size, [VisitAuthorization.valid_from.desc(), VisitAuthorization.id])
    return Page(items=await _auth_outs(db, [r[0] for r in rows]), total=total, page=page, page_size=page_size)


@router.post("/visit-authorizations", response_model=AuthorizationOut, status_code=201)
async def create_authorization(body: AuthorizationIn, ctx: Ctx = Depends(require("visitors.manage")),
                               db: AsyncSession = Depends(get_db)):
    visitor = await db.get(Person, body.visitor_person_id)
    if visitor is None or not visitor.category.is_visitor:
        raise HTTPException(422, {"field": "visitor_person_id", "message": "Elige un visitante registrado."})
    if body.host_person_id:
        host = await db.get(Person, body.host_person_id)
        if host is None or host.category.is_visitor:
            raise HTTPException(422, {"field": "host_person_id", "message": "El responsable debe ser residente o personal."})
    if body.access_point_ids:
        found = (await db.execute(select(func.count()).select_from(AccessPoint)
                                  .where(AccessPoint.id.in_(body.access_point_ids)))).scalar_one()
        if found != len(set(body.access_point_ids)):
            raise HTTPException(422, {"field": "access_point_ids", "message": "Algún punto de acceso no existe."})
    a = VisitAuthorization(**body.model_dump(), created_by=ctx.user.id)
    a.weekdays = sorted(set(body.weekdays)) if body.weekdays else None
    db.add(a)
    await db.flush()
    await audit.record(db, ctx.actor, "visitors.authorize", entity_type="visit_authorization", entity_id=a.id,
                       details={"visitor": visitor.full_name, "until": body.valid_until.isoformat()})
    return (await _auth_outs(db, [a]))[0]


class RevokeIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/visit-authorizations/{aid}/revoke", response_model=AuthorizationOut)
async def revoke_authorization(aid: uuid.UUID, body: RevokeIn, ctx: Ctx = Depends(require("visitors.revoke")),
                               db: AsyncSession = Depends(get_db)):
    a = await db.get(VisitAuthorization, aid)
    if a is None:
        raise HTTPException(404, "La autorización no existe.")
    if a.status != VisitStatus.revoked:
        a.status, a.revoked_at, a.revoked_by, a.revoke_reason = VisitStatus.revoked, clock.now(), ctx.user.id, body.reason
        await audit.record(db, ctx.actor, "visitors.revoke", entity_type="visit_authorization", entity_id=aid,
                           details={"reason": body.reason})
    return (await _auth_outs(db, [a]))[0]
