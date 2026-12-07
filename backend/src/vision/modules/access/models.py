"""Puntos de acceso, cámaras y autorizaciones de visita."""

import enum
import uuid
from datetime import datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    FetchedValue,
    ForeignKey,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    Time,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from vision.db.base import Base, Timestamps, UUIDPk
from vision.modules.persons.models import pg_enum


class AccessPointType(str, enum.Enum):
    pedestrian = "pedestrian"
    vehicular = "vehicular"


class CameraKind(str, enum.Enum):
    rtsp = "rtsp"
    file = "file"
    usb = "usb"


class CameraStatus(str, enum.Enum):
    online = "online"
    offline = "offline"
    degraded = "degraded"
    disabled = "disabled"
    unknown = "unknown"


class VisitStatus(str, enum.Enum):
    active = "active"
    revoked = "revoked"


class AccessPoint(Base, UUIDPk, Timestamps):
    __tablename__ = "access_points"
    code: Mapped[str] = mapped_column(CITEXT, unique=True)
    name: Mapped[str] = mapped_column(String(120))
    location: Mapped[str] = mapped_column(String(200), default="")
    type: Mapped[AccessPointType] = mapped_column(pg_enum(AccessPointType, "access_point_type"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    dedupe_seconds: Mapped[int | None] = mapped_column(Integer)


class Camera(Base, UUIDPk, Timestamps):
    __tablename__ = "cameras"
    __table_args__ = (
        CheckConstraint("processing_fps between 1 and 30", name="fps_range"),
        CheckConstraint("trigger_mode in ('line', 'detection')", name="trigger_mode"),
    )
    name: Mapped[str] = mapped_column(String(120))
    access_point_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("access_points.id", ondelete="RESTRICT"), index=True)
    kind: Mapped[CameraKind] = mapped_column(pg_enum(CameraKind, "camera_kind"))
    source_enc: Mapped[bytes] = mapped_column(LargeBinary)  # URL RTSP, ruta o índice; cifrado
    location: Mapped[str] = mapped_column(String(200), default="")
    # {"a": [x, y], "b": [x, y], "entry": "left"|"right"} en coordenadas normalizadas 0..1
    crossing_line: Mapped[dict] = mapped_column(JSONB)
    processing_fps: Mapped[int] = mapped_column(SmallInteger, default=8)
    # "line": movimiento al cruzar la línea virtual; "detection": al reconocer el rostro (cámara de escritorio)
    trigger_mode: Mapped[str] = mapped_column(String(16), default="line", server_default="line")
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[CameraStatus] = mapped_column(pg_enum(CameraStatus, "camera_status"), default=CameraStatus.unknown)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)

    access_point: Mapped[AccessPoint] = relationship(lazy="joined")


class CameraStatusEvent(Base, UUIDPk):
    __tablename__ = "camera_status_events"
    camera_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("cameras.id", ondelete="CASCADE"), index=True)
    status: Mapped[CameraStatus] = mapped_column(pg_enum(CameraStatus, "camera_status"))
    detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=FetchedValue(), index=True)


class VisitAuthorization(Base, UUIDPk, Timestamps):
    __tablename__ = "visit_authorizations"
    __table_args__ = (CheckConstraint("valid_until > valid_from", name="valid_range"),)
    visitor_person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("persons.id", ondelete="CASCADE"), index=True)
    host_person_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("persons.id", ondelete="SET NULL"))
    reason: Mapped[str] = mapped_column(Text)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    daily_start: Mapped[time | None] = mapped_column(Time)
    daily_end: Mapped[time | None] = mapped_column(Time)
    weekdays: Mapped[list[int] | None] = mapped_column(ARRAY(SmallInteger))  # 1=lunes … 7=domingo
    access_point_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(Uuid))
    status: Mapped[VisitStatus] = mapped_column(pg_enum(VisitStatus, "visit_status"), default=VisitStatus.active)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    revoke_reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
