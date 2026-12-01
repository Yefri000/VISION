"""Desafío de prueba de trabajo autoalojado (D-14).

Se exige solo cuando una cuenta recibe muchos fallos desde varias IP. El servidor emite un desafío
firmado; el navegador busca un `nonce` tal que SHA-256(f"{salt}:{nonce}") empiece con `difficulty`
bits a cero. Encarece los ataques automatizados sin depender de servicios externos.
"""

import base64
import hashlib
import hmac
import json
import secrets

from vision.core import clock
from vision.core.config import get_settings

DIFFICULTY_BITS = 16  # ~65 000 hashes de media: alrededor de un segundo en un navegador
TTL_SECONDS = 120


def _sign(payload: bytes) -> str:
    key = get_settings().secret_key.encode()
    return base64.urlsafe_b64encode(hmac.new(key, b"pow\x1f" + payload, hashlib.sha256).digest()).decode()


def issue() -> dict:
    body = {
        "salt": secrets.token_hex(16),
        "difficulty": DIFFICULTY_BITS,
        "expires": int(clock.now().timestamp()) + TTL_SECONDS,
    }
    raw = json.dumps(body, separators=(",", ":")).encode()
    token = base64.urlsafe_b64encode(raw).decode()
    return {**body, "token": f"{token}.{_sign(raw)}"}


def _leading_zero_bits(digest: bytes) -> int:
    bits = 0
    for byte in digest:
        if byte == 0:
            bits += 8
            continue
        bits += 8 - byte.bit_length()
        break
    return bits


_used: dict[str, int] = {}


def verify(token: str | None, nonce: str | None) -> bool:
    if not token or not nonce or len(nonce) > 32:
        return False
    try:
        raw_b64, sig = token.split(".", 1)
        raw = base64.urlsafe_b64decode(raw_b64.encode())
        if not hmac.compare_digest(sig, _sign(raw)):
            return False
        body = json.loads(raw)
    except (ValueError, json.JSONDecodeError):
        return False
    now = int(clock.now().timestamp())
    if body["expires"] < now:
        return False
    # Un desafío resuelto se acepta una sola vez (por proceso; caduca en TTL_SECONDS).
    for k, exp in list(_used.items()):
        if exp < now:
            del _used[k]
    if body["salt"] in _used:
        return False
    digest = hashlib.sha256(f"{body['salt']}:{nonce}".encode()).digest()
    if _leading_zero_bits(digest) < body["difficulty"]:
        return False
    _used[body["salt"]] = body["expires"]
    return True
