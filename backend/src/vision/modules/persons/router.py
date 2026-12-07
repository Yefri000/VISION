"""Personas, fotografías, referencias faciales, unidades, grupos y asignaciones de residentes."""

import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import and_, delete, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from vision.audit import service as audit
from vision.auth.deps import Ctx, require
from vision.core import crypto
from vision.core.pagination import Page, paginate
from vision.core.timeutil import today
from vision.db.session import get_db
from vision.modules.operations import settings_service
from vision.modules.operations.models import FileDeletionQueue
from vision.modules.persons.models import (
    DocumentType,
    FaceReference,
    Group,
    Person,
    PersonCategory,
    PersonPhoto,
    PersonPresence,
    PersonStatus,
    ResidentAssignment,
    Unit,
)
from vision.storage import files
from vision.vision_engine import faces as fe

router = APIRouter(prefix="/api", tags=["persons"])

MAX_PHOTO_BYTES = 8 * 1024 * 1024


def _doc_ctx(person_id: uuid.UUID) -> str:
    return f"persons.document:{person_id}"


async def notify_gallery(db: AsyncSession) -> None:
    """Avisa al servicio de visión que recargue las referencias faciales."""
    await db.execute(text("SELECT pg_notify('vision_gallery', '')"))


# --- Esquemas ----------------------------------------------------------------------------------

class CategoryOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    requires_unit: bool
    is_visitor: bool


class GroupRef(BaseModel):
    id: uuid.UUID
    name: str
    academic_year: int
    unit_id: uuid.UUID
    unit_name: str


class PersonOut(BaseModel):
    id: uuid.UUID
    first_names: str
    last_names: str
    full_name: str
    institutional_code: str | None
    document_type: DocumentType
    document_masked: str
    category: CategoryOut
    status: PersonStatus
    status_reason: str | None
    notes: str | None
    primary_photo_id: uuid.UUID | None
    face_references: int
    group: GroupRef | None
    inside: bool | None
    created_at: datetime


class PhotoOut(BaseModel):
    id: uuid.UUID
    width: int
    height: int
    created_at: datetime
    has_reference: bool
    quality: float | None


class FaceRefOut(BaseModel):
    id: uuid.UUID
    photo_id: uuid.UUID | None
    model_code: str
    quality: float
    is_active: bool
    created_at: datetime


class PersonIn(BaseModel):
    first_names: str = Field(min_length=1, max_length=100)
    last_names: str = Field(min_length=1, max_length=100)
    institutional_code: str | None = Field(default=None, max_length=40)
    document_type: DocumentType
    document_number: str = Field(min_length=3, max_length=30)
    category_id: uuid.UUID
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("first_names", "last_names")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Este campo es obligatorio.")
        return v

    @field_validator("institutional_code")
    @classmethod
    def _code(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        return v or None

    @field_validator("document_number")
    @classmethod
    def _doc(cls, v: str) -> str:
        v = "".join(v.split()).upper()
        if not all(c.isalnum() or c in "-." for c in v):
            raise ValueError("Usa solo letras, números, punto o guion.")
        return v


class PersonPatch(BaseModel):
    first_names: str | None = Field(default=None, min_length=1, max_length=100)
    last_names: str | None = Field(default=None, min_length=1, max_length=100)
    institutional_code: str | None = Field(default=None, max_length=40)
    document_type: DocumentType | None = None
    document_number: str | None = Field(default=None, min_length=3, max_length=30)
    category_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("first_names", "last_names")
    @classmethod
    def _clean(cls, v: str | None) -> str | None:
        return " ".join(v.split()) if v else v

    @field_validator("document_number")
    @classmethod
    def _doc(cls, v: str | None) -> str | None:
        return "".join(v.split()).upper() if v else v


class StatusIn(BaseModel):
    status: PersonStatus
    reason: str | None = Field(default=None, max_length=500)


# --- Utilidades --------------------------------------------------------------------------------

async def _get(db: AsyncSession, pid: uuid.UUID) -> Person:
    p = (await db.execute(select(Person).where(Person.id == pid).execution_options(populate_existing=True))).scalar_one_or_none()
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "La persona no existe.")
    return p


async def _outs(db: AsyncSession, persons: list[Person]) -> list[PersonOut]:
    ids = [p.id for p in persons]
    if not ids:
        return []
    refs = dict((await db.execute(
        select(FaceReference.person_id, func.count()).where(
            FaceReference.person_id.in_(ids), FaceReference.is_active
        ).group_by(FaceReference.person_id)
    )).all())
    groups = {
        a.person_id: a.group
        for a in (await db.execute(
            select(ResidentAssignment).where(ResidentAssignment.person_id.in_(ids), ResidentAssignment.valid_to.is_(None))
        )).scalars()
    }
    presence = dict((await db.execute(
        select(PersonPresence.person_id, PersonPresence.inside).where(PersonPresence.person_id.in_(ids))
    )).all())
    out = []
    for p in persons:
        g = groups.get(p.id)
        out.append(PersonOut(
            id=p.id, first_names=p.first_names, last_names=p.last_names, full_name=p.full_name,
            institutional_code=p.institutional_code, document_type=p.document_type,
            document_masked=f"•••{p.document_last4}",
            category=CategoryOut(id=p.category.id, code=p.category.code, name=p.category.name,
                                 requires_unit=p.category.requires_unit, is_visitor=p.category.is_visitor),
            status=p.status, status_reason=p.status_reason, notes=p.notes, primary_photo_id=p.primary_photo_id,
            face_references=refs.get(p.id, 0),
            group=GroupRef(id=g.id, name=g.name, academic_year=g.academic_year, unit_id=g.unit_id,
                           unit_name=g.unit.name) if g else None,
            inside=presence.get(p.id), created_at=p.created_at,
        ))
    return out


async def _category(db: AsyncSession, cid: uuid.UUID) -> PersonCategory:
    c = await db.get(PersonCategory, cid)
    if c is None:
        raise HTTPException(422, {"field": "category_id", "message": "La categoría no existe."})
    return c


async def _check_unique(db: AsyncSession, p_id: uuid.UUID | None, doc_type, doc_hash, code) -> None:
    q = select(Person.id).where(Person.document_type == doc_type, Person.document_hash == doc_hash)
    if p_id:
        q = q.where(Person.id != p_id)
    if (await db.execute(q)).first():
        raise HTTPException(409, {"field": "document_number", "message": "Ya existe una persona con ese documento."})
    if code:
        q = select(Person.id).where(Person.institutional_code == code)
        if p_id:
            q = q.where(Person.id != p_id)
        if (await db.execute(q)).first():
            raise HTTPException(409, {"field": "institutional_code", "message": "Ese código institucional ya está asignado."})


# --- Personas ----------------------------------------------------------------------------------

@router.get("/person-categories", response_model=list[CategoryOut])
async def categories(ctx: Ctx = Depends(require("persons.view")), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(PersonCategory).order_by(PersonCategory.name))).scalars()
    return [CategoryOut(id=c.id, code=c.code, name=c.name, requires_unit=c.requires_unit, is_visitor=c.is_visitor)
            for c in rows]


@router.get("/persons", response_model=Page[PersonOut])
async def list_persons(
    q: str | None = Query(default=None, max_length=100),
    category: str | None = None,
    status_: PersonStatus | None = Query(default=None, alias="status"),
    unit_id: uuid.UUID | None = None,
    group_id: uuid.UUID | None = None,
    academic_year: int | None = None,
    inside: bool | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    ctx: Ctx = Depends(require("persons.view")),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Person).join(PersonCategory, Person.category_id == PersonCategory.id)
    if q and q.strip():
        term = q.strip()
        like = f"%{term}%"
        conds = [
            func.concat(Person.first_names, " ", Person.last_names).ilike(like),
            func.concat(Person.last_names, " ", Person.first_names).ilike(like),
            Person.institutional_code.ilike(like),
        ]
        if len(term) >= 3:
            conds.append(Person.document_hash == crypto.lookup_hash("doc", term))
        stmt = stmt.where(or_(*conds))
    if category:
        stmt = stmt.where(PersonCategory.code == category)
    if status_:
        stmt = stmt.where(Person.status == status_)
    if unit_id or group_id or academic_year:
        stmt = stmt.join(ResidentAssignment, and_(ResidentAssignment.person_id == Person.id,
                                                  ResidentAssignment.valid_to.is_(None)))
        stmt = stmt.join(Group, Group.id == ResidentAssignment.group_id)
        if group_id:
            stmt = stmt.where(Group.id == group_id)
        if unit_id:
            stmt = stmt.where(Group.unit_id == unit_id)
        if academic_year:
            stmt = stmt.where(Group.academic_year == academic_year)
    if inside is not None:
        stmt = stmt.outerjoin(PersonPresence, PersonPresence.person_id == Person.id)
        stmt = stmt.where(PersonPresence.inside.is_(True) if inside else or_(
            PersonPresence.inside.is_(False), PersonPresence.inside.is_(None)))
    rows, total = await paginate(db, stmt, page, page_size, [Person.last_names, Person.first_names, Person.id])
    return Page(items=await _outs(db, [r[0] for r in rows]), total=total, page=page, page_size=page_size)


@router.post("/persons", response_model=PersonOut, status_code=201)
async def create_person(body: PersonIn, ctx: Ctx = Depends(require("persons.create")),
                        db: AsyncSession = Depends(get_db)):
    cat = await _category(db, body.category_id)
    doc_hash = crypto.lookup_hash("doc", body.document_number)
    await _check_unique(db, None, body.document_type, doc_hash, body.institutional_code)
    pid = uuid.uuid4()
    p = Person(
        id=pid, first_names=body.first_names, last_names=body.last_names,
        institutional_code=body.institutional_code, document_type=body.document_type,
        document_number_enc=crypto.encrypt(body.document_number, context=_doc_ctx(pid)),
        document_hash=doc_hash, document_last4=body.document_number[-4:], category_id=cat.id,
        notes=body.notes, created_by=ctx.user.id, updated_by=ctx.user.id,
    )
    db.add(p)
    try:
        await db.flush()
    except IntegrityError:
        raise HTTPException(409, {"field": "document_number", "message": "La persona ya está registrada."}) from None
    await audit.record(db, ctx.actor, "persons.create", entity_type="person", entity_id=pid,
                       details={"name": p.full_name, "category": cat.code})
    return (await _outs(db, [await _get(db, pid)]))[0]


@router.get("/persons/{pid}", response_model=PersonOut)
async def get_person(pid: uuid.UUID, ctx: Ctx = Depends(require("persons.view")), db: AsyncSession = Depends(get_db)):
    return (await _outs(db, [await _get(db, pid)]))[0]


@router.get("/persons/{pid}/document")
async def get_document(pid: uuid.UUID, ctx: Ctx = Depends(require("persons.view_sensitive")),
                       db: AsyncSession = Depends(get_db)) -> dict:
    p = await _get(db, pid)
    await audit.record(db, ctx.actor, "persons.view_sensitive", entity_type="person", entity_id=pid)
    return {"document_type": p.document_type.value,
            "document_number": crypto.decrypt(p.document_number_enc, context=_doc_ctx(pid))}


@router.patch("/persons/{pid}", response_model=PersonOut)
async def update_person(pid: uuid.UUID, body: PersonPatch, ctx: Ctx = Depends(require("persons.edit")),
                        db: AsyncSession = Depends(get_db)):
    p = await _get(db, pid)
    ch = body.model_dump(exclude_unset=True)
    changed: dict = {}
    if ch.get("category_id"):
        await _category(db, ch["category_id"])
    doc_type = ch.get("document_type") or p.document_type
    if ch.get("document_number") or "document_type" in ch:
        number = ch.get("document_number") or crypto.decrypt(p.document_number_enc, context=_doc_ctx(pid))
        doc_hash = crypto.lookup_hash("doc", number)
        code = ch["institutional_code"].strip() if ch.get("institutional_code") else p.institutional_code
        await _check_unique(db, pid, doc_type, doc_hash, code)
        p.document_type, p.document_hash = doc_type, doc_hash
        p.document_number_enc = crypto.encrypt(number, context=_doc_ctx(pid))
        p.document_last4 = number[-4:]
        changed["document"] = "actualizado"
    if "institutional_code" in ch:
        code = (ch["institutional_code"] or "").strip() or None
        if code != p.institutional_code:
            await _check_unique(db, pid, p.document_type, p.document_hash, code)
            changed["institutional_code"] = {"from": p.institutional_code, "to": code}
            p.institutional_code = code
    for f in ("first_names", "last_names", "notes", "category_id"):
        if f in ch and ch[f] is not None and ch[f] != getattr(p, f):
            changed[f] = {"from": str(getattr(p, f)), "to": str(ch[f])}
            setattr(p, f, ch[f])
    p.updated_by = ctx.user.id
    await db.flush()
    if changed:
        await audit.record(db, ctx.actor, "persons.update", entity_type="person", entity_id=pid, details=changed)
    return (await _outs(db, [await _get(db, pid)]))[0]


@router.post("/persons/{pid}/status", response_model=PersonOut)
async def set_status(pid: uuid.UUID, body: StatusIn, ctx: Ctx = Depends(require("persons.deactivate")),
                     db: AsyncSession = Depends(get_db)):
    p = await _get(db, pid)
    reason = (body.reason or "").strip() or None
    if body.status != PersonStatus.active and not reason:
        raise HTTPException(422, {"field": "reason", "message": "Indica el motivo del cambio de estado."})
    before = p.status
    p.status, p.status_reason = body.status, reason if body.status != PersonStatus.active else None
    await notify_gallery(db)
    await audit.record(db, ctx.actor, "persons.status", entity_type="person", entity_id=pid,
                       details={"from": before.value, "to": body.status.value, "reason": reason})
    return (await _outs(db, [await _get(db, pid)]))[0]


# --- Fotografías y referencias faciales -----------------------------------------------------------

@router.get("/persons/{pid}/photos", response_model=list[PhotoOut])
async def list_photos(pid: uuid.UUID, ctx: Ctx = Depends(require("persons.view")), db: AsyncSession = Depends(get_db)):
    refs = {r.photo_id: r for r in (await db.execute(
        select(FaceReference).where(FaceReference.person_id == pid, FaceReference.is_active))).scalars()}
    photos = (await db.execute(select(PersonPhoto).where(PersonPhoto.person_id == pid)
                               .order_by(PersonPhoto.created_at.desc()))).scalars()
    return [PhotoOut(id=ph.id, width=ph.width, height=ph.height, created_at=ph.created_at,
                     has_reference=ph.id in refs, quality=refs[ph.id].quality if ph.id in refs else None)
            for ph in photos]


@router.post("/persons/{pid}/photos", response_model=PhotoOut, status_code=201)
async def upload_photo(pid: uuid.UUID, file: UploadFile = File(...),
                       ctx: Ctx = Depends(require("persons.manage_faces")), db: AsyncSession = Depends(get_db)):
    data = await file.read(MAX_PHOTO_BYTES + 1)
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(413, "La fotografía supera 8 MB.")
    return await add_photo(db, ctx, pid, data, source="archivo")


@router.post("/persons/{pid}/photos/from-camera/{camera_id}", response_model=PhotoOut, status_code=201)
async def photo_from_camera(pid: uuid.UUID, camera_id: uuid.UUID,
                            ctx: Ctx = Depends(require("persons.manage_faces", "cameras.view")),
                            db: AsyncSession = Depends(get_db)):
    """Toma la fotografía de referencia de la imagen actual de una cámara de VISION (p. ej. en la puerta)."""
    import time as _time

    live = files.live_dir() / f"{camera_id}.raw.jpg"
    if not live.exists() or _time.time() - live.stat().st_mtime > 6:
        raise HTTPException(409, "La cámara no está transmitiendo ahora. Verifica que el servicio de visión esté activo.")
    return await add_photo(db, ctx, pid, live.read_bytes(), source=f"cámara {camera_id}")


async def add_photo(db: AsyncSession, ctx: Ctx, pid: uuid.UUID, data: bytes, *, source: str) -> PhotoOut:
    p = await _get(db, pid)
    try:
        img = await run_in_threadpool(fe.decode_image, data)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    try:
        engine = fe.shared_engine()
    except fe.ModelsMissing as e:
        raise HTTPException(503, str(e)) from None

    def analyse():
        with engine.lock:
            found = engine.detect(img)
            if len(found) != 1:
                return found, None
            return found, engine.embed(img, found[0])

    found, emb = await run_in_threadpool(analyse)
    if not found:
        raise HTTPException(422, "No se detectó ningún rostro. Usa una foto frontal, bien iluminada y nítida.")
    if len(found) > 1:
        raise HTTPException(422, f"Se detectaron {len(found)} rostros. La foto de referencia debe tener solo uno.")
    settings = await settings_service.get_all(db)
    if found[0].quality < settings["recognition.min_quality"]:
        raise HTTPException(422, f"La calidad del rostro es baja ({found[0].quality:.2f}). "
                                 "Acércate a la cámara, mejora la luz y evita fotos borrosas.")
    jpeg = fe.encode_jpeg(img)
    key, digest = files.save("photos", jpeg, "jpg")
    h, w = img.shape[:2]
    photo = PersonPhoto(person_id=pid, storage_key=key, sha256=digest, width=w, height=h, uploaded_by=ctx.user.id)
    db.add(photo)
    await db.flush()
    db.add(FaceReference(person_id=pid, photo_id=photo.id, model_code=fe.MODEL_CODE, embedding=emb.tobytes(),
                         quality=found[0].quality, created_by=ctx.user.id))
    if p.primary_photo_id is None:
        p.primary_photo_id = photo.id
    await notify_gallery(db)
    await audit.record(db, ctx.actor, "persons.face_reference_add", entity_type="person", entity_id=pid,
                       details={"photo_id": str(photo.id), "quality": found[0].quality, "source": source})
    return PhotoOut(id=photo.id, width=w, height=h, created_at=photo.created_at, has_reference=True,
                    quality=found[0].quality)


@router.get("/persons/{pid}/photos/{photo_id}")
async def get_photo(pid: uuid.UUID, photo_id: uuid.UUID, ctx: Ctx = Depends(require("persons.view")),
                    db: AsyncSession = Depends(get_db)) -> Response:
    ph = await db.get(PersonPhoto, photo_id)
    if ph is None or ph.person_id != pid:
        raise HTTPException(404, "La fotografía no existe.")
    try:
        data = files.read(ph.storage_key)
    except FileNotFoundError:
        raise HTTPException(404, "El archivo de la fotografía no está disponible.") from None
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})


@router.post("/persons/{pid}/photos/{photo_id}/primary", response_model=PersonOut)
async def set_primary(pid: uuid.UUID, photo_id: uuid.UUID, ctx: Ctx = Depends(require("persons.manage_faces")),
                      db: AsyncSession = Depends(get_db)):
    p = await _get(db, pid)
    ph = await db.get(PersonPhoto, photo_id)
    if ph is None or ph.person_id != pid:
        raise HTTPException(404, "La fotografía no existe.")
    p.primary_photo_id = ph.id
    await audit.record(db, ctx.actor, "persons.primary_photo", entity_type="person", entity_id=pid)
    return (await _outs(db, [await _get(db, pid)]))[0]


@router.delete("/persons/{pid}", status_code=204)
async def delete_person(pid: uuid.UUID, ctx: Ctx = Depends(require("persons.delete")),
                        db: AsyncSession = Depends(get_db)) -> None:
    """Eliminación definitiva: borra la ficha, sus fotografías, referencias faciales, asignación y presencia.
    Los movimientos, eventos y alertas ya registrados se conservan sin persona asociada; la auditoría guarda
    el nombre de la persona eliminada."""
    p = await _get(db, pid)
    details = {"full_name": p.full_name, "category": p.category.name if p.category else None}
    keys = (await db.execute(select(PersonPhoto.storage_key).where(PersonPhoto.person_id == pid))).scalars().all()
    p.primary_photo_id = None
    await db.flush()
    for key in keys:
        db.add(FileDeletionQueue(storage_key=key, reason="manual"))
    await db.delete(p)
    await db.flush()
    await notify_gallery(db)
    await audit.record(db, ctx.actor, "persons.delete", entity_type="person", entity_id=pid,
                       details={**details, "photos": len(keys)})


@router.delete("/persons/{pid}/photos/{photo_id}", status_code=204)
async def delete_photo(pid: uuid.UUID, photo_id: uuid.UUID, ctx: Ctx = Depends(require("persons.manage_faces")),
                       db: AsyncSession = Depends(get_db)) -> None:
    p = await _get(db, pid)
    ph = await db.get(PersonPhoto, photo_id)
    if ph is None or ph.person_id != pid:
        raise HTTPException(404, "La fotografía no existe.")
    await db.execute(update(FaceReference).where(FaceReference.photo_id == ph.id).values(is_active=False))
    if p.primary_photo_id == ph.id:
        p.primary_photo_id = None
        await db.flush()
    db.add(FileDeletionQueue(storage_key=ph.storage_key, reason="manual"))
    await db.delete(ph)
    await db.flush()
    other = (await db.execute(select(PersonPhoto.id).where(PersonPhoto.person_id == pid)
                              .order_by(PersonPhoto.created_at.desc()).limit(1))).scalar()
    if p.primary_photo_id is None and other:
        p.primary_photo_id = other
    await notify_gallery(db)
    await audit.record(db, ctx.actor, "persons.photo_delete", entity_type="person", entity_id=pid,
                       details={"photo_id": str(photo_id)})


@router.get("/persons/{pid}/faces", response_model=list[FaceRefOut])
async def list_faces(pid: uuid.UUID, ctx: Ctx = Depends(require("persons.manage_faces")),
                     db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(FaceReference).where(FaceReference.person_id == pid)
                             .order_by(FaceReference.created_at.desc()))).scalars()
    return [FaceRefOut(id=r.id, photo_id=r.photo_id, model_code=r.model_code, quality=r.quality,
                       is_active=r.is_active, created_at=r.created_at) for r in rows]


# --- Unidades, grupos y residentes ---------------------------------------------------------------

class UnitIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=500)
    is_active: bool = True


class UnitOut(UnitIn):
    id: uuid.UUID
    residents: int
    groups: int


class GroupIn(BaseModel):
    unit_id: uuid.UUID
    name: str = Field(min_length=1, max_length=80)
    academic_year: int = Field(ge=1, le=10)
    is_active: bool = True


class GroupOut(GroupIn):
    id: uuid.UUID
    unit_name: str
    residents: int


class AssignIn(BaseModel):
    group_id: uuid.UUID
    valid_from: date | None = None


async def _resident_counts(db: AsyncSession, col) -> dict:
    return dict((await db.execute(
        select(col, func.count()).select_from(ResidentAssignment)
        .join(Group, Group.id == ResidentAssignment.group_id)
        .join(Person, Person.id == ResidentAssignment.person_id)
        .where(ResidentAssignment.valid_to.is_(None), Person.status == PersonStatus.active).group_by(col)
    )).all())


@router.get("/units", response_model=list[UnitOut])
async def list_units(ctx: Ctx = Depends(require("residents.view")), db: AsyncSession = Depends(get_db)):
    res = await _resident_counts(db, Group.unit_id)
    grp = dict((await db.execute(select(Group.unit_id, func.count()).group_by(Group.unit_id))).all())
    units = (await db.execute(select(Unit).order_by(Unit.name))).scalars()
    return [UnitOut(id=u.id, code=u.code, name=u.name, description=u.description, is_active=u.is_active,
                    residents=res.get(u.id, 0), groups=grp.get(u.id, 0)) for u in units]


@router.post("/units", response_model=UnitOut, status_code=201)
async def create_unit(body: UnitIn, ctx: Ctx = Depends(require("residents.manage")), db: AsyncSession = Depends(get_db)):
    if (await db.execute(select(Unit.id).where(Unit.code == body.code.strip()))).first():
        raise HTTPException(409, {"field": "code", "message": "Ya existe una unidad con ese código."})
    u = Unit(code=body.code.strip(), name=body.name.strip(), description=body.description, is_active=body.is_active)
    db.add(u)
    await db.flush()
    await audit.record(db, ctx.actor, "residents.unit_create", entity_type="unit", entity_id=u.id, details={"code": u.code})
    return UnitOut(id=u.id, code=u.code, name=u.name, description=u.description, is_active=u.is_active, residents=0, groups=0)


@router.patch("/units/{uid}", response_model=UnitOut)
async def update_unit(uid: uuid.UUID, body: UnitIn, ctx: Ctx = Depends(require("residents.manage")),
                      db: AsyncSession = Depends(get_db)):
    u = await db.get(Unit, uid)
    if u is None:
        raise HTTPException(404, "La unidad no existe.")
    if (await db.execute(select(Unit.id).where(Unit.code == body.code.strip(), Unit.id != uid))).first():
        raise HTTPException(409, {"field": "code", "message": "Ya existe una unidad con ese código."})
    u.code, u.name, u.description, u.is_active = body.code.strip(), body.name.strip(), body.description, body.is_active
    await audit.record(db, ctx.actor, "residents.unit_update", entity_type="unit", entity_id=uid)
    res = await _resident_counts(db, Group.unit_id)
    grp = (await db.execute(select(func.count()).select_from(Group).where(Group.unit_id == uid))).scalar_one()
    return UnitOut(id=u.id, code=u.code, name=u.name, description=u.description, is_active=u.is_active,
                   residents=res.get(uid, 0), groups=grp)


@router.delete("/units/{uid}", status_code=204)
async def delete_unit(uid: uuid.UUID, ctx: Ctx = Depends(require("residents.manage")),
                      db: AsyncSession = Depends(get_db)) -> None:
    u = await db.get(Unit, uid)
    if u is None:
        raise HTTPException(404, "La unidad no existe.")
    n = (await db.execute(select(func.count()).select_from(Group).where(Group.unit_id == uid))).scalar_one()
    if n:
        raise HTTPException(409, f"La unidad tiene {n} {'grupo' if n == 1 else 'grupos'}: elimínalos primero.")
    details = {"code": u.code, "name": u.name}
    await db.delete(u)
    await db.flush()
    await audit.record(db, ctx.actor, "residents.unit_delete", entity_type="unit", entity_id=uid, details=details)


@router.get("/groups", response_model=list[GroupOut])
async def list_groups(unit_id: uuid.UUID | None = None, academic_year: int | None = None,
                      ctx: Ctx = Depends(require("residents.view")), db: AsyncSession = Depends(get_db)):
    res = await _resident_counts(db, Group.id)
    stmt = select(Group)
    if unit_id:
        stmt = stmt.where(Group.unit_id == unit_id)
    if academic_year:
        stmt = stmt.where(Group.academic_year == academic_year)
    rows = (await db.execute(stmt.order_by(Group.academic_year, Group.name))).scalars()
    return [GroupOut(id=g.id, unit_id=g.unit_id, unit_name=g.unit.name, name=g.name, academic_year=g.academic_year,
                     is_active=g.is_active, residents=res.get(g.id, 0)) for g in rows]


@router.post("/groups", response_model=GroupOut, status_code=201)
async def create_group(body: GroupIn, ctx: Ctx = Depends(require("residents.manage")), db: AsyncSession = Depends(get_db)):
    if await db.get(Unit, body.unit_id) is None:
        raise HTTPException(422, {"field": "unit_id", "message": "La unidad no existe."})
    g = Group(unit_id=body.unit_id, name=body.name.strip(), academic_year=body.academic_year, is_active=body.is_active)
    db.add(g)
    try:
        await db.flush()
    except IntegrityError:
        raise HTTPException(409, {"field": "name", "message": "Ese grupo ya existe en la unidad para ese año."}) from None
    g = (await db.execute(select(Group).where(Group.id == g.id))).scalar_one()
    await audit.record(db, ctx.actor, "residents.group_create", entity_type="group", entity_id=g.id)
    return GroupOut(id=g.id, unit_id=g.unit_id, unit_name=g.unit.name, name=g.name, academic_year=g.academic_year,
                    is_active=g.is_active, residents=0)


@router.patch("/groups/{gid}", response_model=GroupOut)
async def update_group(gid: uuid.UUID, body: GroupIn, ctx: Ctx = Depends(require("residents.manage")),
                       db: AsyncSession = Depends(get_db)):
    g = await db.get(Group, gid)
    if g is None:
        raise HTTPException(404, "El grupo no existe.")
    g.unit_id, g.name, g.academic_year, g.is_active = body.unit_id, body.name.strip(), body.academic_year, body.is_active
    try:
        await db.flush()
    except IntegrityError:
        raise HTTPException(409, {"field": "name", "message": "Ese grupo ya existe en la unidad para ese año."}) from None
    g = (await db.execute(select(Group).where(Group.id == gid).execution_options(populate_existing=True))).scalar_one()
    await audit.record(db, ctx.actor, "residents.group_update", entity_type="group", entity_id=gid)
    res = await _resident_counts(db, Group.id)
    return GroupOut(id=g.id, unit_id=g.unit_id, unit_name=g.unit.name, name=g.name, academic_year=g.academic_year,
                    is_active=g.is_active, residents=res.get(gid, 0))


@router.delete("/groups/{gid}", status_code=204)
async def delete_group(gid: uuid.UUID, ctx: Ctx = Depends(require("residents.manage")),
                       db: AsyncSession = Depends(get_db)) -> None:
    """Solo un grupo sin residentes asignados actualmente; su historial de asignaciones pasadas se borra
    y la auditoría conserva la eliminación."""
    g = await db.get(Group, gid)
    if g is None:
        raise HTTPException(404, "El grupo no existe.")
    n = (await db.execute(select(func.count()).select_from(ResidentAssignment).where(
        ResidentAssignment.group_id == gid, ResidentAssignment.valid_to.is_(None)))).scalar_one()
    if n:
        raise HTTPException(409, f"El grupo tiene {n} {'residente asignado' if n == 1 else 'residentes asignados'}: "
                                 "asígnalos a otro grupo o quítales la asignación primero.")
    past = (await db.execute(delete(ResidentAssignment).where(ResidentAssignment.group_id == gid))).rowcount
    details = {"name": g.name, "academic_year": g.academic_year, "unit_id": str(g.unit_id), "past_assignments": past}
    await db.delete(g)
    await db.flush()
    await audit.record(db, ctx.actor, "residents.group_delete", entity_type="group", entity_id=gid, details=details)


@router.put("/persons/{pid}/assignment", response_model=PersonOut)
async def assign(pid: uuid.UUID, body: AssignIn, ctx: Ctx = Depends(require("residents.manage")),
                 db: AsyncSession = Depends(get_db)):
    p = await _get(db, pid)
    if not p.category.requires_unit:
        raise HTTPException(422, f"Solo se asignan a grupos las personas de categoría residente, no {p.category.name.lower()}.")
    g = await db.get(Group, body.group_id)
    if g is None or not g.is_active:
        raise HTTPException(422, {"field": "group_id", "message": "El grupo no existe o está inactivo."})
    start = body.valid_from or today()
    current = (await db.execute(select(ResidentAssignment).where(
        ResidentAssignment.person_id == pid, ResidentAssignment.valid_to.is_(None)))).scalar_one_or_none()
    if current and current.group_id == g.id:
        return (await _outs(db, [p]))[0]
    if current:
        current.valid_to = start
        await db.flush()
    db.add(ResidentAssignment(person_id=pid, group_id=g.id, valid_from=start, assigned_by=ctx.user.id))
    await db.flush()
    await audit.record(db, ctx.actor, "residents.assign", entity_type="person", entity_id=pid,
                       details={"group_id": str(g.id), "previous_group_id": str(current.group_id) if current else None})
    return (await _outs(db, [p]))[0]


@router.delete("/persons/{pid}/assignment", response_model=PersonOut)
async def unassign(pid: uuid.UUID, ctx: Ctx = Depends(require("residents.manage")), db: AsyncSession = Depends(get_db)):
    p = await _get(db, pid)
    current = (await db.execute(select(ResidentAssignment).where(
        ResidentAssignment.person_id == pid, ResidentAssignment.valid_to.is_(None)))).scalar_one_or_none()
    if current:
        current.valid_to = today()
        await audit.record(db, ctx.actor, "residents.unassign", entity_type="person", entity_id=pid)
    await db.flush()
    return (await _outs(db, [p]))[0]


class AssignmentOut(BaseModel):
    group: GroupRef
    valid_from: date
    valid_to: date | None


@router.get("/persons/{pid}/assignments", response_model=list[AssignmentOut])
async def assignment_history(pid: uuid.UUID, ctx: Ctx = Depends(require("residents.view")),
                             db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(ResidentAssignment).where(ResidentAssignment.person_id == pid)
                             .order_by(ResidentAssignment.valid_from.desc(), ResidentAssignment.created_at.desc()))).scalars()
    return [AssignmentOut(group=GroupRef(id=a.group.id, name=a.group.name, academic_year=a.group.academic_year,
                                         unit_id=a.group.unit_id, unit_name=a.group.unit.name),
                          valid_from=a.valid_from, valid_to=a.valid_to) for a in rows]
