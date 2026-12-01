"""Cifrado de datos sensibles en columnas (AES-256-GCM) y hash de búsqueda (HMAC)."""

import base64
import os
from functools import lru_cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from vision.core.config import get_settings
from vision.core.security import keyed_hash

_VERSION = b"\x01"


@lru_cache
def _aead() -> AESGCM:
    key = base64.urlsafe_b64decode(get_settings().data_key.encode())
    if len(key) != 32:
        raise RuntimeError("VISION_DATA_KEY debe ser de 32 bytes en base64")
    return AESGCM(key)


def encrypt(text: str, *, context: str) -> bytes:
    nonce = os.urandom(12)
    return _VERSION + nonce + _aead().encrypt(nonce, text.encode(), context.encode())


def decrypt(blob: bytes, *, context: str) -> str:
    if not blob or blob[:1] != _VERSION:
        raise ValueError("Formato de dato cifrado desconocido")
    return _aead().decrypt(blob[1:13], blob[13:], context.encode()).decode()


def lookup_hash(kind: str, value: str) -> bytes:
    """Hash determinista para buscar/garantizar unicidad sin descifrar."""
    normalized = "".join(value.split()).upper()
    return keyed_hash("lookup", kind, normalized)
