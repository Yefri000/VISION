"""Historial operativo (vence a los 3 meses de su creación) y tablas de mantenimiento.

`expires_at` lo asigna un trigger de PostgreSQL al insertar (docs/05-retencion.md §5.2); la aplicación
nunca lo envía ni puede modificarlo.
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    FetchedValue,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vision.db.base import Base, UUIDPk
from vision.modules.persons.models import PersonStatus, pg_enum


class IdentificationResult(str, enum.Enum):
    identified = "identified"
    unknown = "unknown"
    uncertain = "uncertain"
    technical_error = "technical_error"


class ReviewStatus(str, enum.Enum):
    none = "none"
    pending = "pending"
    confirmed = "confirmed"
    rejected = "rejected"


class Direction(str, enum.Enum):
    entry = "in"
    exit = "out"


class AuthorizationResult(str, enum.Enum):
    authorized = "authorized"
    denied = "denied"
    not_evaluated = "not_evaluated"


class MovementSource(str, enum.Enum):
    automatic = "automatic"
    manual = "manual"


class AlertType(str, enum.Enum):
    unknown_person = "unknown_person"
    inactive_person = "inactive_person"
    suspended_person = "suspended_person"
    uncertain_match = "uncertain_match"
    camera_offline = "camera_offline"
    processing_error = "processing_error"
    repeated_attempts = "repeated_attempts"
    pending_review = "pending_review"
    unauthorized_entry = "unauthorized_entry"


class AlertPriority(str, enum.Enum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class AlertStatus(str, enum.Enum):
    open = "open"
    acknowledged = "acknowledged"
    in_progress = "in_progress"
    resolved = "resolved"
    dismissed = "dismissed"


def _created():
    return mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)


def _expires():
    return mapped_column(DateTime(timezone=True), server_default=FetchedValue(), index=True)


class EvidenceFile(Base, UUIDPk):
    __tablename__ = "evidence_files"
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    sha256: Mapped[str] = mapped_column(String(64))
    mime: Mapped[str] = mapped_column(String(40))
    size_bytes: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))  # face_crop | frame
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = _expires()


class RecognitionEvent(Base, UUIDPk):
    __tablename__ = "recognition_events"
    __table_args__ = (Index("ix_recognition_review", "review_status", postgresql_where=text("review_status = 'pending'")),)
    camera_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cameras.id", ondelete="SET NULL"), index=True)
    track_ref: Mapped[str] = mapped_column(String(64))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    candidate_person_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("persons.id", ondelete="SET NULL"), index=True
    )
    similarity: Mapped[float | None] = mapped_column(Float)
    quality: Mapped[float | None] = mapped_column(Float)
    frames: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[IdentificationResult] = mapped_column(pg_enum(IdentificationResult, "identification_result"))
    person_status_at_event: Mapped[PersonStatus | None] = mapped_column(pg_enum(PersonStatus, "person_status"))
    crossed_line: Mapped[bool] = mapped_column(Boolean, default=False)
    direction: Mapped[Direction | None] = mapped_column(pg_enum(Direction, "direction"))
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("evidence_files.id", ondelete="RESTRICT"))
    review_status: Mapped[ReviewStatus] = mapped_column(pg_enum(ReviewStatus, "review_status"), default=ReviewStatus.none)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = _expires()


class Movement(Base, UUIDPk):
    __tablename__ = "movements"
    __table_args__ = (
        Index("ix_movements_person_time", "person_id", "occurred_at"),
        Index("ix_movements_point_time", "access_point_id", "occurred_at"),
    )
    person_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("persons.id", ondelete="SET NULL"))
    direction: Mapped[Direction] = mapped_column(pg_enum(Direction, "direction"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    access_point_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("access_points.id", ondelete="RESTRICT"))
    camera_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cameras.id", ondelete="SET NULL"))
    recognition_event_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("recognition_events.id", ondelete="SET NULL")
    )
    identification_result: Mapped[IdentificationResult] = mapped_column(
        pg_enum(IdentificationResult, "identification_result")
    )
    authorization_result: Mapped[AuthorizationResult] = mapped_column(
        pg_enum(AuthorizationResult, "authorization_result")
    )
    authorization_reason: Mapped[str | None] = mapped_column(Text)
    source: Mapped[MovementSource] = mapped_column(pg_enum(MovementSource, "movement_source"))
    note: Mapped[str | None] = mapped_column(Text)
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("evidence_files.id", ondelete="RESTRICT"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = _expires()


class Alert(Base, UUIDPk):
    __tablename__ = "alerts"
    __table_args__ = (Index("ix_alerts_status_time", "status", "created_at"),)
    number: Mapped[int] = mapped_column(BigInteger, Identity(always=True), unique=True)
    type: Mapped[AlertType] = mapped_column(pg_enum(AlertType, "alert_type"))
    priority: Mapped[AlertPriority] = mapped_column(pg_enum(AlertPriority, "alert_priority"))
    status: Mapped[AlertStatus] = mapped_column(pg_enum(AlertStatus, "alert_status"), default=AlertStatus.open)
    description: Mapped[str] = mapped_column(Text)
    person_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("persons.id", ondelete="SET NULL"))
    access_point_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("access_points.id", ondelete="SET NULL"))
    camera_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("cameras.id", ondelete="SET NULL"))
    recognition_event_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("recognition_events.id", ondelete="SET NULL")
    )
    movement_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("movements.id", ondelete="SET NULL"))
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("evidence_files.id", ondelete="RESTRICT"))
    assigned_to: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = _expires()


class AlertAction(Base, UUIDPk):
    __tablename__ = "alert_actions"
    alert_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("alerts.id", ondelete="CASCADE"), index=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    actor_label: Mapped[str] = mapped_column(String(150))
    action: Mapped[str] = mapped_column(String(20))
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FileDeletionQueue(Base):
    __tablename__ = "file_deletion_queue"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    storage_key: Mapped[str] = mapped_column(String(255))
    reason: Mapped[str] = mapped_column(String(20))
    enqueued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)


class RetentionRun(Base, UUIDPk):
    __tablename__ = "retention_runs"
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(12))  # running | success | partial | failed
    cutoff_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    counts: Mapped[dict] = mapped_column(JSONB, default=dict)
    files_deleted: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list] = mapped_column(JSONB, default=list)


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
