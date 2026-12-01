"""Fichas permanentes de personas, unidades, grupos y referencias faciales (no afectadas por la retención)."""

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from vision.db.base import Base, Timestamps, UUIDPk


def pg_enum(e: type[enum.Enum], name: str) -> Enum:
    return Enum(e, name=name, values_callable=lambda x: [m.value for m in x])


class PersonStatus(str, enum.Enum):
    active = "active"
    inactive = "inactive"
    suspended = "suspended"


class DocumentType(str, enum.Enum):
    ci = "ci"
    passport = "passport"
    other = "other"


class PersonCategory(Base, UUIDPk):
    __tablename__ = "person_categories"
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    requires_unit: Mapped[bool] = mapped_column(Boolean, default=False)
    is_visitor: Mapped[bool] = mapped_column(Boolean, default=False)


class Person(Base, UUIDPk, Timestamps):
    __tablename__ = "persons"
    __table_args__ = (
        UniqueConstraint("document_type", "document_hash", name="uq_persons_document"),
        Index("ix_persons_names", "last_names", "first_names"),
    )

    institutional_code: Mapped[str | None] = mapped_column(CITEXT, unique=True)
    first_names: Mapped[str] = mapped_column(String(100))
    last_names: Mapped[str] = mapped_column(String(100))
    document_type: Mapped[DocumentType] = mapped_column(pg_enum(DocumentType, "document_type"))
    document_number_enc: Mapped[bytes] = mapped_column(LargeBinary)
    document_hash: Mapped[bytes] = mapped_column(LargeBinary)
    document_last4: Mapped[str] = mapped_column(String(4))
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("person_categories.id", ondelete="RESTRICT"))
    status: Mapped[PersonStatus] = mapped_column(pg_enum(PersonStatus, "person_status"), default=PersonStatus.active)
    status_reason: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    primary_photo_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("person_photos.id", ondelete="SET NULL", use_alter=True, name="fk_persons_primary_photo")
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    category: Mapped[PersonCategory] = relationship(lazy="joined")

    @property
    def full_name(self) -> str:
        return f"{self.first_names} {self.last_names}"


class PersonPhoto(Base, UUIDPk):
    __tablename__ = "person_photos"
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("persons.id", ondelete="CASCADE"), index=True)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    sha256: Mapped[str] = mapped_column(String(64))
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FaceReference(Base, UUIDPk):
    __tablename__ = "face_references"
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("persons.id", ondelete="CASCADE"), index=True)
    photo_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("person_photos.id", ondelete="SET NULL"))
    model_code: Mapped[str] = mapped_column(String(40))
    embedding: Mapped[bytes] = mapped_column(LargeBinary)  # float32 normalizado
    quality: Mapped[float] = mapped_column(Float)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Unit(Base, UUIDPk, Timestamps):
    __tablename__ = "units"
    code: Mapped[str] = mapped_column(CITEXT, unique=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Group(Base, UUIDPk, Timestamps):
    __tablename__ = "groups"
    __table_args__ = (UniqueConstraint("unit_id", "name", "academic_year", name="uq_groups_unit_name_year"),)
    unit_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("units.id", ondelete="RESTRICT"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    academic_year: Mapped[int] = mapped_column(SmallInteger)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    unit: Mapped[Unit] = relationship(lazy="joined")


class ResidentAssignment(Base, UUIDPk):
    __tablename__ = "resident_assignments"
    __table_args__ = (
        Index("uq_resident_current", "person_id", unique=True, postgresql_where=text("valid_to IS NULL")),
    )
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("persons.id", ondelete="CASCADE"), index=True)
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id", ondelete="RESTRICT"), index=True)
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    group: Mapped[Group] = relationship(lazy="joined")


class PersonPresence(Base):
    """Estado actual derivado de movimientos confirmados. No es historial: no vence a los 3 meses."""

    __tablename__ = "person_presence"
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("persons.id", ondelete="CASCADE"), primary_key=True)
    inside: Mapped[bool] = mapped_column(Boolean)
    last_movement_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_access_point_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("access_points.id", ondelete="SET NULL")
    )
