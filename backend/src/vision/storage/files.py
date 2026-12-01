"""Almacenamiento privado de archivos (fotos, evidencias, exportaciones) bajo VISION_DATA_DIR.

Nunca se sirven como estáticos: la API verifica permisos y entrega el contenido.
"""

import hashlib
import os
import uuid
from datetime import datetime
from pathlib import Path

from vision.core.config import get_settings


def root() -> Path:
    p = Path(get_settings().data_dir).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def path_for(key: str) -> Path:
    base = root()
    p = (base / key).resolve()
    if base not in p.parents:
        raise ValueError("Ruta fuera del almacenamiento")
    return p


def save(area: str, data: bytes, ext: str, when: datetime | None = None) -> tuple[str, str]:
    """Guarda y devuelve (storage_key, sha256). Escritura atómica."""
    sub = when.strftime("%Y/%m/%d") if when else ""
    key = "/".join(x for x in (area, sub, f"{uuid.uuid4().hex}.{ext}") if x)
    p = path_for(key)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, p)
    return key, hashlib.sha256(data).hexdigest()


def read(key: str) -> bytes:
    return path_for(key).read_bytes()


def delete(key: str) -> bool:
    """Borra el archivo. Devuelve True si ya no existe (borrado ahora o antes)."""
    p = path_for(key)
    try:
        p.unlink()
    except FileNotFoundError:
        pass
    return not p.exists()


def live_dir() -> Path:
    p = root() / "live"
    p.mkdir(parents=True, exist_ok=True)
    return p
