"""Configuración operativa editable desde la interfaz (tabla system_settings).

Cada clave tiene un valor por defecto, límites y descripción. Los valores son propuestas pendientes de
calibración (docs/README.md, decisiones D-12/D-13 y fase 3).
"""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vision.modules.operations.models import SystemSetting


@dataclass(frozen=True)
class Spec:
    default: float | int
    minimum: float
    maximum: float
    label: str
    help: str
    unit: str = ""


SPECS: dict[str, Spec] = {
    "recognition.identify_threshold": Spec(
        0.42, 0.25, 0.9, "Similitud para identificar",
        "Similitud coseno media mínima para dar por identificada a una persona.",
    ),
    "recognition.uncertain_threshold": Spec(
        0.33, 0.15, 0.8, "Similitud para coincidencia incierta",
        "Por debajo de este valor la persona se considera desconocida; entre ambos umbrales, incierta.",
    ),
    "recognition.min_quality": Spec(
        0.35, 0.0, 1.0, "Calidad mínima del rostro",
        "Rostros con calidad menor no se comparan (tamaño, nitidez y confianza del detector).",
    ),
    "recognition.min_track_frames": Spec(
        3, 1, 30, "Fotogramas mínimos por seguimiento",
        "Un seguimiento con menos fotogramas útiles se descarta como ruido.",
    ),
    "movements.dedupe_seconds": Spec(
        60, 5, 3600, "Intervalo antiduplicado",
        "Tiempo mínimo entre dos movimientos de la misma persona, dirección y punto de acceso.", "s",
    ),
    "cameras.offline_after_seconds": Spec(
        30, 10, 600, "Cámara desconectada tras",
        "Sin fotogramas durante este tiempo, la cámara se marca desconectada y se genera una alerta.", "s",
    ),
}


def _coerce(key: str, value: Any) -> float | int:
    spec = SPECS[key]
    v = float(value)
    if not spec.minimum <= v <= spec.maximum:
        raise ValueError(f"{spec.label}: debe estar entre {spec.minimum:g} y {spec.maximum:g}.")
    return int(v) if isinstance(spec.default, int) else round(v, 4)


async def get_all(db: AsyncSession) -> dict[str, float | int]:
    rows = {r.key: r.value.get("v") for r in (await db.execute(select(SystemSetting))).scalars()}
    return {k: rows.get(k, s.default) for k, s in SPECS.items()}


async def update(db: AsyncSession, values: dict[str, Any], user_id) -> dict[str, tuple]:
    current = await get_all(db)
    changes: dict[str, tuple] = {}
    for key, raw in values.items():
        if key not in SPECS:
            raise ValueError(f"Parámetro desconocido: {key}")
        new = _coerce(key, raw)
        if new != current[key]:
            changes[key] = (current[key], new)
            row = await db.get(SystemSetting, key)
            if row is None:
                db.add(SystemSetting(key=key, value={"v": new}, updated_by=user_id))
            else:
                row.value, row.updated_by = {"v": new}, user_id
    merged = {**current, **{k: v[1] for k, v in changes.items()}}
    if merged["recognition.uncertain_threshold"] >= merged["recognition.identify_threshold"]:
        raise ValueError("El umbral de coincidencia incierta debe ser menor que el de identificación.")
    await db.flush()
    return changes
