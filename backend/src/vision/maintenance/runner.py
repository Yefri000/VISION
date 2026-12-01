"""Proceso de mantenimiento: salud de cámaras, retención diaria, cola de archivos y verificación de auditoría."""

import asyncio
import logging
from datetime import datetime, time, timedelta

from sqlalchemy import text

from vision.audit import service as audit
from vision.core import clock
from vision.core.timeutil import tz
from vision.db.session import session_factory
from vision.maintenance.retention import last_success, process_deletion_queue, run_retention
from vision.modules.operations.health import mark_stale_cameras
from vision.modules.operations.models import AlertType
from vision.modules.operations.service import create_alert

log = logging.getLogger("vision.maintenance")
RUN_AT = time(3, 0)  # hora local de la depuración diaria
LOCK_KEY = 7_242_100


def next_run(after: datetime) -> datetime:
    local = after.astimezone(tz())
    target = datetime.combine(local.date(), RUN_AT, tzinfo=tz())
    return target if target > local else target + timedelta(days=1)


async def daily() -> None:
    await run_retention()
    async with session_factory()() as db, db.begin():
        ok, bad = await audit.verify_chain(db)
        if not ok:
            await create_alert(db, AlertType.processing_error,
                               f"La cadena de auditoría está alterada desde el registro {bad}.")
        await db.execute(text("DELETE FROM sessions WHERE absolute_expires_at < now() - interval '30 days' "
                              "OR revoked_at < now() - interval '30 days'"))
        await db.execute(text("DELETE FROM auth_throttle WHERE updated_at < now() - interval '2 days'"))


async def run_forever() -> None:
    # Una sola instancia: lock de sesión en PostgreSQL, mantenido mientras viva el proceso.
    async with session_factory()() as lockdb:
        if not (await lockdb.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})).scalar():
            log.warning("Otra instancia de mantenimiento está activa; esta termina.")
            return
        async with session_factory()() as db:
            last = await last_success(db)
        if last is None or clock.now() - last > timedelta(hours=24):
            log.info("Sin depuración exitosa en 24 h: se ejecuta ahora.")
            try:
                await daily()
            except Exception:
                log.exception("Falló la depuración inicial")
        due = next_run(clock.now())
        tick = 0
        while True:
            try:
                async with session_factory()() as db, db.begin():
                    await mark_stale_cameras(db)
                if tick % 240 == 0:  # cada hora: reintentos de archivos pendientes
                    await process_deletion_queue()
                if clock.now() >= due:
                    await daily()
                    due = next_run(clock.now())
            except Exception:
                log.exception("Error en mantenimiento; se reintenta en el siguiente ciclo")
            tick += 1
            await asyncio.sleep(15)
