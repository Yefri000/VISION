from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from vision.core import clock
from vision.core.config import get_settings


def tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def local_now() -> datetime:
    return clock.now().astimezone(tz())


def today() -> date:
    return local_now().date()


def day_bounds(d: date) -> tuple[datetime, datetime]:
    """Inicio y fin (exclusivo) del día local `d`, como instantes con zona."""
    start = datetime.combine(d, time.min, tzinfo=tz())
    return start, start + timedelta(days=1)


def range_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    return day_bounds(start)[0], day_bounds(end)[1]
