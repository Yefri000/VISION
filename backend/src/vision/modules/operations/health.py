"""Estado de las cámaras: transiciones registradas como eventos y alertas al desconectarse."""

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload

from vision.core import clock
from vision.modules.access.models import Camera, CameraStatus, CameraStatusEvent
from vision.modules.operations import settings_service
from vision.modules.operations.models import Alert, AlertStatus, AlertType
from vision.modules.operations.service import create_alert, notify


async def set_camera_status(db: AsyncSession, camera_id: uuid.UUID, online: bool, error: str | None) -> None:
    cam = (await db.execute(
        select(Camera).options(lazyload(Camera.access_point)).where(Camera.id == camera_id).with_for_update()
    )).scalar_one_or_none()
    if cam is None or not cam.is_enabled:
        return
    now = clock.now()
    new = CameraStatus.online if online else CameraStatus.offline
    if online:
        cam.last_seen_at = now
    if cam.status == new:
        if not online:
            cam.last_error = error
        return
    previous = cam.status
    cam.status, cam.last_error = new, (None if online else error)
    db.add(CameraStatusEvent(camera_id=cam.id, status=new, detail=error))
    await notify(db, "camera", id=str(cam.id), status=new.value, name=cam.name)
    if new == CameraStatus.offline and previous != CameraStatus.offline:
        await create_alert(db, AlertType.camera_offline, f"La cámara {cam.name} se desconectó. {error or ''}".strip(),
                           camera_id=cam.id, access_point_id=cam.access_point_id)
    if new == CameraStatus.online:
        # La reconexión cierra automáticamente la alerta de desconexión abierta.
        for a in (await db.execute(select(Alert).where(
            Alert.camera_id == cam.id, Alert.type == AlertType.camera_offline,
            Alert.status.in_([AlertStatus.open, AlertStatus.acknowledged, AlertStatus.in_progress]),
        ))).scalars():
            a.status, a.resolved_at = AlertStatus.resolved, now


async def mark_stale_cameras(db: AsyncSession) -> int:
    """Cámaras sin imágenes recientes (p. ej. el servicio de visión se detuvo) pasan a desconectadas."""
    limit = int((await settings_service.get_all(db))["cameras.offline_after_seconds"])
    cutoff = clock.now() - timedelta(seconds=limit)
    stale = (await db.execute(select(Camera.id).where(
        Camera.is_enabled, Camera.status != CameraStatus.offline,
        (Camera.last_seen_at.is_(None)) | (Camera.last_seen_at < cutoff),
        Camera.created_at < cutoff,
    ))).scalars().all()
    for cid in stale:
        await set_camera_status(db, cid, False, f"Sin imágenes durante más de {limit} s.")
    return len(stale)
