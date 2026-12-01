"""Importa todos los modelos para que Alembic y la siembra conozcan el esquema completo."""

from vision.audit.models import AuditLog  # noqa: F401
from vision.db.base import Base  # noqa: F401
from vision.modules.identity.models import (  # noqa: F401
    AuthSession,
    AuthThrottle,
    Permission,
    Role,
    RolePermission,
    User,
    UserPermissionOverride,
)
