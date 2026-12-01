"""Eventos en vivo: el servicio de visión y la API publican con NOTIFY; aquí se reenvían por WebSocket."""

import asyncio
import contextlib
import json
import logging

import asyncpg
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from vision.auth import sessions
from vision.authz.permissions import effective_permissions
from vision.core.config import get_settings
from vision.db.session import session_factory

log = logging.getLogger("vision.realtime")
router = APIRouter()

# Qué permiso hace falta para recibir cada tipo de evento.
EVENT_PERMISSION = {
    "movement": "movements.view",
    "alert": "alerts.view",
    "alert_update": "alerts.view",
    "recognition": "recognition.view",
    "camera": "cameras.view",
    "camera_config": "cameras.view",
    "settings": "settings.view",
}


class Hub:
    def __init__(self) -> None:
        self.clients: dict[WebSocket, set[str]] = {}
        self.task: asyncio.Task | None = None

    def ensure_started(self) -> None:
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self._listen())

    async def _listen(self) -> None:
        dsn = get_settings().database_url.replace("postgresql+asyncpg://", "postgresql://")
        while True:
            conn = None
            try:
                conn = await asyncpg.connect(dsn)
                queue: asyncio.Queue[str] = asyncio.Queue()
                await conn.add_listener("vision_events", lambda *args: queue.put_nowait(args[3]))
                while True:
                    payload = await queue.get()
                    await self.broadcast(payload)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # reconexión ante caídas de la BD
                log.warning("Canal en vivo interrumpido: %s", e)
                await asyncio.sleep(3)
            finally:
                if conn is not None:
                    with contextlib.suppress(Exception):
                        await conn.close()

    async def broadcast(self, payload: str) -> None:
        try:
            kind = json.loads(payload).get("type", "")
        except json.JSONDecodeError:
            return
        need = EVENT_PERMISSION.get(kind)
        for ws, perms in list(self.clients.items()):
            if need and need not in perms:
                continue
            try:
                await ws.send_text(payload)
            except Exception:
                self.clients.pop(ws, None)

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            with contextlib.suppress(BaseException):
                await self.task


hub = Hub()


@router.websocket("/api/ws")
async def events(ws: WebSocket) -> None:
    origin = ws.headers.get("origin")
    host = ws.headers.get("host", "")
    if origin and origin.split("://", 1)[-1] != host and origin not in get_settings().allowed_origins:
        await ws.close(code=4403)
        return
    async with session_factory()() as db:
        sess = await sessions.resolve(db, ws.cookies.get(sessions.cookie_name()))
        if sess is None or sess.user.must_change_password:
            await ws.close(code=4401)
            return
        perms = effective_permissions(sess.user)
        await db.commit()
    await ws.accept()
    hub.ensure_started()
    hub.clients[ws] = perms
    try:
        while True:
            await ws.receive_text()  # el cliente solo envía pings
    except WebSocketDisconnect:
        pass
    finally:
        hub.clients.pop(ws, None)
