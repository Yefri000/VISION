"""Catálogo de permisos y matriz de roles inicial (docs/03-seguridad-roles.md, pendiente D-06).

Es la fuente de verdad para la siembra de la base de datos: `vision seed` sincroniza estas tablas.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class P:
    code: str
    description: str
    sensitive: bool = False

    @property
    def module(self) -> str:
        return self.code.split(".")[0]


PERMISSIONS: list[P] = [
    P("dashboard.view", "Ver dashboard"),
    P("monitoring.view", "Ver monitoreo en vivo", True),
    P("recognition.view", "Ver eventos de reconocimiento"),
    P("recognition.review", "Confirmar o rechazar coincidencias dudosas"),
    P("persons.view", "Ver fichas de personas"),
    P("persons.view_sensitive", "Ver documento e información autorizada", True),
    P("persons.create", "Crear personas"),
    P("persons.edit", "Editar personas"),
    P("persons.deactivate", "Desactivar, suspender y reactivar personas"),
    P("persons.manage_faces", "Gestionar fotografías y referencias faciales", True),
    P("persons.delete", "Eliminar personas de forma definitiva", True),
    P("residents.view", "Ver unidades, grupos y asignaciones"),
    P("residents.manage", "Gestionar unidades, grupos y asignaciones"),
    P("movements.view", "Ver movimientos"),
    P("movements.manual", "Registrar o corregir movimientos manualmente"),
    P("movements.export", "Exportar movimientos", True),
    P("alerts.view", "Ver alertas"),
    P("alerts.manage", "Asignar, atender y resolver alertas"),
    P("cameras.view", "Ver estado de cámaras"),
    P("cameras.manage", "Registrar y configurar cámaras"),
    P("visitors.view", "Ver visitantes y autorizaciones"),
    P("visitors.manage", "Registrar visitantes y autorizaciones"),
    P("visitors.revoke", "Revocar autorizaciones de visita"),
    P("reports.view", "Ver reportes"),
    P("reports.export", "Exportar reportes", True),
    P("users.view", "Ver usuarios"),
    P("users.manage", "Crear, editar y desactivar usuarios"),
    P("users.manage_permissions", "Cambiar roles y excepciones de permisos", True),
    P("audit.view", "Ver auditoría", True),
    P("audit.export", "Exportar auditoría", True),
    P("settings.view", "Ver configuración"),
    P("settings.manage", "Modificar configuración"),
    P("maintenance.view", "Ver mantenimiento y retención"),
]

ALL = {p.code for p in PERMISSIONS}

ROLES: dict[str, tuple[str, str, set[str]]] = {
    "admin": ("Administrador del sistema", "Acceso completo a la administración del sistema.", set(ALL)),
    "supervisor": (
        "Supervisor",
        "Supervisa la operación diaria, revisa coincidencias y atiende alertas.",
        {
            "dashboard.view", "monitoring.view", "recognition.view", "recognition.review",
            "persons.view", "persons.view_sensitive", "persons.create", "persons.edit",
            "persons.deactivate", "persons.manage_faces", "residents.view", "movements.view",
            "movements.manual", "movements.export", "alerts.view", "alerts.manage", "cameras.view",
            "visitors.view", "visitors.manage", "visitors.revoke", "reports.view", "reports.export",
            "settings.view",
        },
    ),
    "operator": (
        "Operador de control",
        "Atiende los puntos de acceso y el monitoreo.",
        {
            "dashboard.view", "monitoring.view", "recognition.view", "recognition.review",
            "persons.view", "residents.view", "movements.view", "alerts.view", "alerts.manage",
            "cameras.view", "visitors.view", "visitors.manage",
        },
    ),
    "management": (
        "Personal de gestión",
        "Mantiene fichas de personas, residentes y visitantes.",
        {
            "dashboard.view", "persons.view", "persons.view_sensitive", "persons.create",
            "persons.edit", "persons.deactivate", "persons.manage_faces", "residents.view",
            "residents.manage", "movements.view", "movements.export", "visitors.view",
            "visitors.manage", "visitors.revoke", "reports.view", "reports.export",
        },
    ),
    "auditor": (
        "Auditor",
        "Consulta registros y auditoría sin modificar datos.",
        {
            "dashboard.view", "recognition.view", "persons.view", "residents.view",
            "movements.view", "movements.export", "alerts.view", "cameras.view", "visitors.view",
            "reports.view", "reports.export", "users.view", "audit.view", "audit.export",
            "settings.view", "maintenance.view",
        },
    ),
}

ADMIN_ROLE = "admin"

for _code, (_n, _d, _perms) in ROLES.items():
    assert _perms <= ALL, f"Permisos desconocidos en rol {_code}: {_perms - ALL}"
