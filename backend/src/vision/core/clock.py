"""Reloj inyectable: todo el backend obtiene la hora desde aquí para poder simular fechas en pruebas."""

from datetime import UTC, datetime
from typing import Callable

_now: Callable[[], datetime] = lambda: datetime.now(UTC)  # noqa: E731


def now() -> datetime:
    return _now()


def set_clock(fn: Callable[[], datetime] | None) -> None:
    """Solo para pruebas. `None` restaura el reloj real."""
    global _now
    _now = fn or (lambda: datetime.now(UTC))
