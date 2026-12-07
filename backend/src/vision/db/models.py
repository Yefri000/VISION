"""Importa todos los modelos para que Alembic y la siembra conozcan el esquema completo."""

from vision.audit.models import AuditLog  # noqa: F401
from vision.db.base import Base  # noqa: F401
from vision.modules.access.models import (  # noqa: F401
    AccessPoint,
    Camera,
    CameraStatusEvent,
    VisitAuthorization,
)
from vision.modules.identity.models import (  # noqa: F401
    AuthSession,
    AuthThrottle,
    Permission,
    Role,
    RolePermission,
    User,
    UserPermissionOverride,
)
from vision.modules.operations.models import (  # noqa: F401
    Alert,
    AlertAction,
    EvidenceFile,
    FileDeletionQueue,
    Movement,
    RecognitionEvent,
    RetentionRun,
    SystemSetting,
)
from vision.modules.persons.models import (  # noqa: F401
    FaceReference,
    Group,
    Person,
    PersonCategory,
    PersonPhoto,
    PersonPresence,
    ResidentAssignment,
    Unit,
)
