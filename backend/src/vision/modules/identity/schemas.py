import re
import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from vision.modules.identity.models import OverrideEffect, User, UserStatus

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,39}$")


class RoleRef(BaseModel):
    id: uuid.UUID
    code: str
    name: str


class UserOut(BaseModel):
    id: uuid.UUID
    username: str
    email: str
    full_name: str
    role: RoleRef
    status: UserStatus
    must_change_password: bool
    created_at: datetime
    last_login_at: datetime | None


def user_out(u: User) -> UserOut:
    return UserOut(
        id=u.id, username=u.username, email=u.email, full_name=u.full_name,
        role=RoleRef(id=u.role.id, code=u.role.code, name=u.role.name),
        status=u.status, must_change_password=u.must_change_password,
        created_at=u.created_at, last_login_at=u.last_login_at,
    )


class MeOut(BaseModel):
    user: UserOut
    permissions: list[str]
    csrf_token: str
    must_change_password: bool


class UserPage(BaseModel):
    items: list[UserOut]
    total: int
    page: int
    page_size: int


def _username(v: str) -> str:
    v = v.strip().lower()
    if not USERNAME_RE.match(v):
        raise ValueError(
            "Usa de 3 a 40 caracteres: letras minúsculas, números, punto, guion o guion bajo; "
            "debe empezar con letra o número."
        )
    return v


class UserCreate(BaseModel):
    username: str
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    role_id: uuid.UUID
    temporary_password: str | None = Field(default=None, max_length=128)
    active: bool = True

    _u = field_validator("username")(_username)

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        return " ".join(v.split())


class UserUpdate(BaseModel):
    username: str | None = None
    email: EmailStr | None = None
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    role_id: uuid.UUID | None = None

    @field_validator("username")
    @classmethod
    def _u(cls, v: str | None) -> str | None:
        return _username(v) if v is not None else None

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        return " ".join(v.split()) if v is not None else None


class UserCreated(BaseModel):
    user: UserOut
    temporary_password: str  # se muestra una sola vez


class PasswordResetOut(BaseModel):
    temporary_password: str  # se muestra una sola vez


class PermissionOut(BaseModel):
    code: str
    module: str
    description: str
    is_sensitive: bool


class RoleOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    description: str
    permissions: list[str]
    user_count: int


class OverrideIn(BaseModel):
    permission: str
    effect: OverrideEffect
    reason: str = Field(min_length=3, max_length=500)


class OverridesIn(BaseModel):
    overrides: list[OverrideIn]


class OverrideOut(BaseModel):
    permission: str
    effect: OverrideEffect
    reason: str
    created_at: datetime


class UserPermissionsOut(BaseModel):
    role_permissions: list[str]
    overrides: list[OverrideOut]
    effective: list[str]
