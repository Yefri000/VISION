"""Conservación de tres meses: borrado diario de registros operativos vencidos (docs/05-retencion.md).

Cada fila vence en su propio `expires_at` (asignado por trigger). El borrado se hace en lotes cortos;
las evidencias pasan por `file_deletion_queue` en la misma transacción para que ningún archivo quede huérfano.
"""

import logging
import time
from datetime import datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from vision.audit import service as audit
from vision.audit.service import Actor
from vision.core import clock
from vision.db.session import session_factory
from vision.modules.operations.models import AlertType, FileDeletionQueue, RetentionRun
from vision.modules.operations.service import create_alert
from vision.storage import files

log = logging.getLogger("vision.retention")
SYSTEM = Actor(None, "mantenimiento")
BATCH = 5000
# Orden: primero quien referencia, al final las evidencias.
TABLES = ["alerts", "movements", "recognition_events", "camera_status_events"]
MAX_ATTEMPTS = 10


async def _delete_batches(table: str, cutoff: datetime) -> int:
    total = 0
    while True:
        async with session_factory()() as db, db.begin():
            n = (await db.execute(text(
                f"DELETE FROM {table} WHERE id IN (SELECT id FROM {table} WHERE expires_at <= :c LIMIT {BATCH})"
            ), {"c": cutoff})).rowcount or 0
        total += n
        if n < BATCH:
            return total


async def _delete_evidence(cutoff: datetime) -> int:
    total = 0
    while True:
        async with session_factory()() as db, db.begin():
            rows = (await db.execute(text(f"""
                SELECT e.id, e.storage_key FROM evidence_files e
                WHERE e.expires_at <= :c
                  AND NOT EXISTS (SELECT 1 FROM movements m WHERE m.evidence_id = e.id)
                  AND NOT EXISTS (SELECT 1 FROM recognition_events r WHERE r.evidence_id = e.id)
                  AND NOT EXISTS (SELECT 1 FROM alerts a WHERE a.evidence_id = e.id)
                LIMIT {BATCH}"""), {"c": cutoff})).all()
            if rows:
                db.add_all(FileDeletionQueue(storage_key=k, reason="retention") for _, k in rows)
                await db.execute(text("DELETE FROM evidence_files WHERE id = ANY(:ids)"), {"ids": [r[0] for r in rows]})
        total += len(rows)
        if len(rows) < BATCH:
            return total


async def process_deletion_queue() -> tuple[int, list[str]]:
    """Borra los archivos pendientes. Los fallos se reintentan en la siguiente ejecución."""
    deleted, errors = 0, []
    async with session_factory()() as db, db.begin():
        pending = (await db.execute(select(FileDeletionQueue).where(
            FileDeletionQueue.done_at.is_(None), FileDeletionQueue.attempts < MAX_ATTEMPTS
        ).order_by(FileDeletionQueue.id).limit(20000).with_for_update(skip_locked=True))).scalars().all()
        for item in pending:
            try:
                if not files.delete(item.storage_key):
                    raise OSError("el archivo sigue existiendo")
                item.done_at = clock.now()
                deleted += 1
            except Exception as e:
                item.attempts += 1
                item.last_error = str(e)[:500]
                errors.append(f"{item.storage_key}: {e}")
    return deleted, errors


async def sweep_orphans(min_age: timedelta = timedelta(hours=24)) -> int:
    """Archivos de evidencia sin fila en la base de datos (p. ej. por un corte durante la escritura)."""
    base = files.root() / "evidence"
    if not base.exists():
        return 0
    limit = time.time() - min_age.total_seconds()
    candidates = [p for p in base.rglob("*.jpg") if p.stat().st_mtime < limit]
    if not candidates:
        return 0
    keys = [p.relative_to(files.root()).as_posix() for p in candidates]
    async with session_factory()() as db, db.begin():
        known = set((await db.execute(text("SELECT storage_key FROM evidence_files WHERE storage_key = ANY(:k)"),
                                      {"k": keys})).scalars())
        queued = set((await db.execute(text(
            "SELECT storage_key FROM file_deletion_queue WHERE done_at IS NULL AND storage_key = ANY(:k)"),
            {"k": keys})).scalars())
        orphans = [k for k in keys if k not in known and k not in queued]
        db.add_all(FileDeletionQueue(storage_key=k, reason="orphan") for k in orphans)
    return len(orphans)


async def run_retention(cutoff: datetime | None = None, orphan_age: timedelta = timedelta(hours=24)) -> RetentionRun:
    cutoff = cutoff or clock.now()
    async with session_factory()() as db, db.begin():
        run = RetentionRun(started_at=clock.now(), status="running", cutoff_at=cutoff, counts={}, errors=[])
        db.add(run)
    counts: dict[str, int] = {}
    errors: list[str] = []
    for table in TABLES:
        try:
            counts[table] = await _delete_batches(table, cutoff)
        except Exception as e:
            log.exception("Retención: fallo en %s", table)
            errors.append(f"{table}: {e}")
    try:
        counts["evidence_files"] = await _delete_evidence(cutoff)
    except Exception as e:
        errors.append(f"evidence_files: {e}")
    try:
        counts["orphans_found"] = await sweep_orphans(orphan_age)
    except Exception as e:
        errors.append(f"huérfanos: {e}")
    deleted, file_errors = await process_deletion_queue()
    errors.extend(file_errors[:50])
    status = "success" if not errors else ("partial" if counts else "failed")
    async with session_factory()() as db, db.begin():
        r = await db.get(RetentionRun, run.id)
        r.finished_at, r.status, r.counts, r.files_deleted, r.errors = clock.now(), status, counts, deleted, errors
        await audit.record(db, SYSTEM, "maintenance.retention_run", entity_type="retention_run", entity_id=r.id,
                           details={"status": status, "counts": counts, "files_deleted": deleted})
        if status != "success":
            await create_alert(db, AlertType.processing_error,
                               f"La depuración de registros vencidos terminó con estado {status}: {len(errors)} errores.")
    log.info("Retención %s: %s, archivos borrados %d", status, counts, deleted)
    async with session_factory()() as db:
        return await db.get(RetentionRun, run.id)


async def last_success(db: AsyncSession) -> datetime | None:
    return (await db.execute(select(RetentionRun.finished_at).where(RetentionRun.status == "success")
                             .order_by(RetentionRun.finished_at.desc()).limit(1))).scalar()
