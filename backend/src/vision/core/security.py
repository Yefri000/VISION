"""Primitivas criptográficas: hash de contraseñas (Argon2id), tokens opacos y HMAC."""

import hashlib
import hmac
import secrets
import string

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from vision.core.config import get_settings

# Parámetros RFC 9106 "low memory" recomendados por OWASP para Argon2id.
_hasher = PasswordHasher(time_cost=3, memory_cost=64 * 1024, parallelism=4)

# Hash de una contraseña aleatoria descartada: se verifica contra él cuando el usuario no existe,
# para que la respuesta tarde lo mismo exista o no la cuenta.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(32))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def new_token() -> str:
    """Token opaco de 256 bits para cookies de sesión."""
    return secrets.token_urlsafe(32)


def sha256(value: str) -> bytes:
    return hashlib.sha256(value.encode()).digest()


def keyed_hash(*parts: str) -> bytes:
    """HMAC-SHA256 con la clave del servidor. Para claves de throttling sin guardar IPs/usuarios en claro."""
    key = get_settings().secret_key.encode()
    return hmac.new(key, "\x1f".join(parts).encode(), hashlib.sha256).digest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


_ALPHABET = string.ascii_letters + string.digits
_SYMBOLS = "-_.!?#%+="


def generate_temporary_password(length: int = 16) -> str:
    """Contraseña temporal aleatoria con letras, dígitos y símbolos."""
    while True:
        pwd = "".join(secrets.choice(_ALPHABET + _SYMBOLS) for _ in range(length))
        if (
            any(c.islower() for c in pwd)
            and any(c.isupper() for c in pwd)
            and any(c.isdigit() for c in pwd)
        ):
            return pwd


_COMMON_PASSWORDS = {
    "123456789012", "contraseña123", "contrasena123", "password1234", "passwordpassword",
    "qwertyuiop12", "administrador", "admin1234567", "123456123456", "111111111111",
    "escuelamilitar", "emi123456789", "bolivia12345", "visionvision",
}


def password_problems(password: str, *, username: str = "", email: str = "", full_name: str = "") -> list[str]:
    """Devuelve una lista de motivos por los que la contraseña no es aceptable (vacía si es válida)."""
    s = get_settings()
    problems: list[str] = []
    if len(password) < s.password_min_length:
        problems.append(f"Debe tener al menos {s.password_min_length} caracteres.")
    if len(password) > 128:
        problems.append("Debe tener como máximo 128 caracteres.")
    lowered = password.lower()
    if lowered in _COMMON_PASSWORDS or len(set(password)) < 4:
        problems.append("Es demasiado común o predecible.")
    personal = [username, email.split("@")[0] if email else ""] + full_name.split()
    if any(p and len(p) >= 4 and p.lower() in lowered for p in personal):
        problems.append("No debe contener tu nombre, usuario o correo.")
    return problems
