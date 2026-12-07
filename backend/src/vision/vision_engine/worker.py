"""Servicio de visión: un hilo por cámara (captura + inferencia) y un bucle asíncrono que persiste.

Publica para el monitoreo `data/live/<camara>.jpg` (imagen anotada) y `<camara>.raw.jpg` (sin anotar, para
configurar la línea). Son archivos que se sobrescriben: no forman historial.
"""

import asyncio
import contextlib
import json
import logging
import os
import queue
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import asyncpg
import cv2
import numpy as np
from sqlalchemy import select

from vision.core import crypto
from vision.core.config import get_settings
from vision.db.session import session_factory
from vision.modules.access.models import Camera, CameraKind
from vision.modules.operations import settings_service
from vision.modules.operations.health import set_camera_status
from vision.modules.operations.models import (
    AlertType,
    Direction,
    EvidenceFile,
    IdentificationResult,
    MovementSource,
    RecognitionEvent,
    ReviewStatus,
)
from vision.modules.operations.service import create_alert, notify, register_movement
from vision.modules.persons.models import FaceReference, Person, PersonStatus
from vision.storage import files
from vision.vision_engine.faces import FaceEngine, Gallery, crop_jpeg
from vision.vision_engine.tracker import Line, Tracker, Vote, decide

log = logging.getLogger("vision.worker")

MAX_SAMPLES = 8
EMBEDS_PER_FRAME = 3
DETECTION_VOTES = 4  # modo "al detectar": comparaciones necesarias antes de decidir y registrar
COLORS = {"identified": (90, 200, 60), "uncertain": (40, 170, 245), "unknown": (70, 70, 235), "pending": (230, 200, 120)}


@dataclass
class CamConfig:
    id: uuid.UUID
    name: str
    kind: CameraKind
    source: str
    fps: int
    line: Line
    access_point_id: uuid.UUID
    trigger_mode: str = "line"

    @property
    def signature(self) -> str:
        return json.dumps([self.kind.value, self.source, self.fps, self.line.a, self.line.b, self.line.entry,
                           str(self.access_point_id), self.trigger_mode])


class Shared:
    """Estado compartido con los hilos (se reemplaza completo, nunca se modifica en sitio)."""

    def __init__(self) -> None:
        self.gallery = Gallery()
        self.people: dict[uuid.UUID, tuple[str, PersonStatus]] = {}
        self.settings: dict = {k: s.default for k, s in settings_service.SPECS.items()}


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + f".{threading.get_ident()}.tmp")
    tmp.write_bytes(data)
    for _ in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:  # Windows: el lector tiene el archivo abierto un instante
            time.sleep(0.01)
    with contextlib.suppress(OSError):
        tmp.unlink()


class CameraRunner(threading.Thread):
    def __init__(self, cfg: CamConfig, shared: Shared, out: "queue.Queue[dict]") -> None:
        super().__init__(daemon=True, name=f"cam-{cfg.name}")
        self.cfg, self.shared, self.out = cfg, shared, out
        self.stop_event = threading.Event()
        self.live = files.live_dir()

    def emit(self, kind: str, **data) -> None:
        self.out.put({"kind": kind, "camera_id": self.cfg.id, **data})

    def _open(self) -> cv2.VideoCapture:
        if self.cfg.kind == CameraKind.usb:
            idx = int(self.cfg.source)
            cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW) if os.name == "nt" else cv2.VideoCapture(idx)
        else:
            cap = cv2.VideoCapture(self.cfg.source)
        return cap

    def run(self) -> None:
        try:
            engine = FaceEngine()
        except Exception as e:
            self.emit("status", online=False, error=f"No se pudieron cargar los modelos: {e}")
            return
        while not self.stop_event.is_set():
            cap = self._open()
            if not cap.isOpened():
                self.emit("status", online=False, error="No se pudo abrir la fuente de video.")
                cap.release()
                self.stop_event.wait(5)
                continue
            try:
                self._loop(cap, engine)
            except Exception as e:  # el hilo nunca muere por un fotograma
                log.exception("Error en cámara %s", self.cfg.name)
                self.emit("status", online=False, error=f"Error de procesamiento: {e}")
                self.stop_event.wait(3)
            finally:
                cap.release()

    def _loop(self, cap: cv2.VideoCapture, engine: FaceEngine) -> None:
        tracker = Tracker(self.cfg.line)
        interval = 1.0 / self.cfg.fps
        src_fps = cap.get(cv2.CAP_PROP_FPS) or 25
        is_file = self.cfg.kind == CameraKind.file
        last_proc = last_beat = last_raw = 0.0
        failures = 0
        while not self.stop_event.is_set():
            t_read = time.monotonic()
            ok, frame = cap.read()
            if not ok or frame is None:
                if is_file:  # cámara virtual: el video se repite
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                failures += 1
                if failures > 25:
                    self.emit("status", online=False, error="La cámara dejó de enviar imágenes.")
                    return
                time.sleep(0.05)
                continue
            failures = 0
            now = time.monotonic()
            if is_file:
                time.sleep(max(0.0, 1.0 / src_fps - (now - t_read)))
            if now - last_beat > 2:
                last_beat = now
                self.emit("status", online=True, error=None)
            if now - last_proc < interval:
                continue
            last_proc = now
            self._process(frame, engine, tracker, now)
            if now - last_raw > 2:
                last_raw = now
                ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if ok:
                    _atomic_write(self.live / f"{self.cfg.id}.raw.jpg", buf.tobytes())

    def _process(self, frame: np.ndarray, engine: FaceEngine, tracker: Tracker, t: float) -> None:
        h, w = frame.shape[:2]
        st = self.shared.settings
        faces = engine.detect(frame)
        matched, ended = tracker.update([f.box for f in faces], t, (w, h))
        budget = EMBEDS_PER_FRAME
        for tr, di in matched:
            f = faces[di]
            if f.quality > tr.best_quality:

                tr.best_quality, tr.best_crop = f.quality, crop_jpeg(frame, f)
            if budget and f.quality >= st["recognition.min_quality"] and tr.wants_sample(MAX_SAMPLES):
                budget -= 1
                emb = engine.embed(frame, f)
                best = self.shared.gallery.best(emb, 2)
                if best:
                    first = best[0]
                    second = best[1][1] if len(best) > 1 else -1.0
                    pid = first[0] if first[1] >= st["recognition.uncertain_threshold"] else None
                    tr.add_vote(Vote(pid, float(first[1]), float(second)), MAX_SAMPLES)
                else:
                    tr.add_vote(Vote(None, 0.0, -1.0), MAX_SAMPLES)
            ident = decide(tr.votes, st["recognition.identify_threshold"], st["recognition.uncertain_threshold"])
            if not tr.votes:
                tr.label, tr.color = "Analizando…", COLORS["pending"]
            elif ident.result == "identified":
                name, status = self.shared.people.get(ident.person_id, ("Identificada", PersonStatus.active))
                tr.label = name if status == PersonStatus.active else f"{name} ({'suspendida' if status == PersonStatus.suspended else 'inactiva'})"
                tr.color = COLORS["identified"] if status == PersonStatus.active else COLORS["unknown"]
            elif ident.result == "uncertain":
                tr.label, tr.color = "Coincidencia incierta", COLORS["uncertain"]
            else:
                tr.label, tr.color = "Desconocida", COLORS["unknown"]
            if self.cfg.trigger_mode == "detection":
                # Cámara de escritorio: se registra una entrada por seguimiento, en cuanto hay votos suficientes.
                if (not tr.emitted_side and tr.frames >= st["recognition.min_track_frames"]
                        and len(tr.votes) >= DETECTION_VOTES):
                    tr.emitted_side = 1
                    self._emit_track(tr, crossed=True, direction="in")
                continue
            direction = tracker.crossing(tr)
            if direction and tr.frames >= st["recognition.min_track_frames"]:
                tr.emitted_side = tr.current_side
                self._emit_track(tr, crossed=True, direction=direction)
        for tr in ended:
            if tr.emitted_side == 0 and tr.frames >= st["recognition.min_track_frames"] and tr.votes:
                self._emit_track(tr, crossed=False, direction=None)
        self._publish(frame, tracker)

    def _emit_track(self, tr, *, crossed: bool, direction: str | None) -> None:
        st = self.shared.settings
        ident = decide(tr.votes, st["recognition.identify_threshold"], st["recognition.uncertain_threshold"])
        self.emit("track", ref=tr.ref, first=tr.first_t, last=tr.last_t, frames=tr.frames, votes=len(tr.votes),
                  result=ident.result, person_id=ident.person_id, similarity=ident.similarity,
                  quality=tr.best_quality, crossed=crossed, direction=direction, crop=tr.best_crop,
                  at=datetime.now(UTC))

    def _publish(self, frame: np.ndarray, tracker: Tracker) -> None:
        h, w = frame.shape[:2]
        img = frame.copy()
        if self.cfg.trigger_mode == "line":
            (ax, ay), (bx, by) = tracker.line.a, tracker.line.b
            cv2.line(img, (int(ax * w), int(ay * h)), (int(bx * w), int(by * h)), (40, 160, 255), 2, cv2.LINE_AA)
        for tr in tracker.tracks:
            x, y, bw, bh = (int(v) for v in tr.box)
            cv2.rectangle(img, (x, y), (x + bw, y + bh), tr.color, 2, cv2.LINE_AA)
            label = tr.label or "…"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
            cv2.rectangle(img, (x, max(0, y - th - 8)), (x + tw + 8, y), tr.color, -1)
            cv2.putText(img, label, (x + 4, y - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (20, 20, 20), 1, cv2.LINE_AA)
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if ok:
            _atomic_write(self.live / f"{self.cfg.id}.jpg", buf.tobytes())


class VisionService:
    def __init__(self) -> None:
        self.shared = Shared()
        self.out: queue.Queue[dict] = queue.Queue(maxsize=2000)
        self.runners: dict[uuid.UUID, CameraRunner] = {}
        self.configs: dict[uuid.UUID, CamConfig] = {}
        self.gallery_dirty = asyncio.Event()
        # Último movimiento sin identificar por cámara: evita una alerta por cada parpadeo del detector
        # cuando un rostro desconocido sigue frente a la cámara (las personas identificadas ya tienen antiduplicado).
        self.last_unidentified: dict[uuid.UUID, float] = {}

    async def load_gallery(self) -> None:
        async with session_factory()() as db:
            rows = (await db.execute(
                select(FaceReference.person_id, FaceReference.embedding)
                .join(Person, Person.id == FaceReference.person_id).where(FaceReference.is_active)
            )).all()
            people = {p.id: (p.full_name, p.status) for p in (await db.execute(select(Person))).scalars()}
            self.shared.settings = await settings_service.get_all(db)
        self.shared.gallery = Gallery.from_rows([(r[0], r[1]) for r in rows])
        self.shared.people = people
        log.info("Galería cargada: %d referencias de %d personas", len(rows), len(set(r[0] for r in rows)))

    async def sync_cameras(self) -> None:
        async with session_factory()() as db:
            cams = (await db.execute(select(Camera).where(Camera.is_enabled))).scalars().all()
            self.shared.settings = await settings_service.get_all(db)
        wanted: dict[uuid.UUID, CamConfig] = {}
        for c in cams:
            src = crypto.decrypt(c.source_enc, context=f"cameras.source:{c.id}")
            ln = c.crossing_line
            wanted[c.id] = CamConfig(c.id, c.name, c.kind, src, c.processing_fps,
                                     Line(tuple(ln["a"]), tuple(ln["b"]), ln["entry"]), c.access_point_id,
                                     c.trigger_mode)
        for cid in list(self.runners):
            if cid not in wanted or wanted[cid].signature != self.configs[cid].signature:
                self.runners.pop(cid).stop_event.set()
                self.configs.pop(cid, None)
        for cid, cfg in wanted.items():
            if cid not in self.runners:
                r = CameraRunner(cfg, self.shared, self.out)
                self.runners[cid], self.configs[cid] = r, cfg
                r.start()
                log.info("Cámara iniciada: %s", cfg.name)

    async def listen(self) -> None:
        dsn = get_settings().database_url.replace("postgresql+asyncpg://", "postgresql://")
        while True:
            try:
                conn = await asyncpg.connect(dsn)
                await conn.add_listener("vision_gallery", lambda *a: self.gallery_dirty.set())
                await conn.add_listener("vision_events", lambda *a: self._on_event(a[3]))
                while True:
                    await asyncio.sleep(30)
                    await conn.execute("SELECT 1")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("Escucha de la BD interrumpida: %s", e)
                await asyncio.sleep(3)

    def _on_event(self, payload: str) -> None:
        with contextlib.suppress(Exception):
            if json.loads(payload).get("type") in ("camera_config", "settings"):
                self.gallery_dirty.set()

    async def handle(self, ev: dict) -> None:
        cid = ev["camera_id"]
        async with session_factory()() as db, db.begin():
            if ev["kind"] == "status":
                await set_camera_status(db, cid, ev["online"], ev.get("error"))
                return
            point_id = self.configs[cid].access_point_id if cid in self.configs else None
            evidence_id = None
            if ev["crop"]:
                key, digest = files.save("evidence", ev["crop"], "jpg", ev["at"])
                evf = EvidenceFile(storage_key=key, sha256=digest, mime="image/jpeg", size_bytes=len(ev["crop"]),
                                   kind="face_crop")
                db.add(evf)
                await db.flush()
                evidence_id = evf.id
            person = await db.get(Person, ev["person_id"]) if ev["person_id"] else None
            result = IdentificationResult(ev["result"])
            elapsed = max(0.0, ev["last"] - ev["first"])
            first_seen = datetime.fromtimestamp(ev["at"].timestamp() - elapsed, UTC)
            rec = RecognitionEvent(
                camera_id=cid, track_ref=ev["ref"], first_seen_at=first_seen, last_seen_at=ev["at"],
                candidate_person_id=person.id if person else None, similarity=ev["similarity"],
                quality=ev["quality"], frames=ev["frames"], result=result,
                person_status_at_event=person.status if person else None, crossed_line=ev["crossed"],
                direction=Direction(ev["direction"]) if ev["direction"] else None, evidence_id=evidence_id,
                review_status=ReviewStatus.pending if result == IdentificationResult.uncertain and ev["crossed"]
                else ReviewStatus.none,
            )
            db.add(rec)
            await db.flush()
            await notify(db, "recognition", id=str(rec.id), result=result.value,
                         person=person.full_name if person else None, crossed=ev["crossed"])
            cfg = self.configs.get(cid)
            if (ev["crossed"] and point_id and result != IdentificationResult.identified
                    and cfg is not None and cfg.trigger_mode == "detection"):
                now = ev["at"].timestamp()
                window = self.shared.settings.get("movements.dedupe_seconds", 60)
                if now - self.last_unidentified.get(cid, 0.0) < window:
                    return  # el evento de reconocimiento queda en el historial; no se repite movimiento ni alerta
                self.last_unidentified[cid] = now
            if ev["crossed"] and point_id:
                await register_movement(
                    db, person=person if result == IdentificationResult.identified else None,
                    direction=Direction(ev["direction"]), access_point_id=point_id, occurred_at=ev["at"],
                    identification=result, source=MovementSource.automatic, camera_id=cid,
                    recognition_event_id=rec.id, evidence_id=evidence_id,
                )
                if result == IdentificationResult.uncertain:
                    cand = f" Posible: {person.full_name}." if person else ""
                    await create_alert(db, AlertType.uncertain_match, f"Coincidencia incierta en {self.configs[cid].name}.{cand}",
                                       person_id=person.id if person else None, access_point_id=point_id,
                                       camera_id=cid, recognition_event_id=rec.id, evidence_id=evidence_id)

    async def consume(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            ev = await loop.run_in_executor(None, self.out.get)
            try:
                await self.handle(ev)
            except Exception:
                log.exception("No se pudo guardar un evento de visión")

    async def run(self) -> None:
        await self.load_gallery()
        await self.sync_cameras()
        tasks = [asyncio.create_task(self.listen()), asyncio.create_task(self.consume())]
        try:
            period = get_settings().worker_reload_seconds
            while True:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self.gallery_dirty.wait(), timeout=period)
                if self.gallery_dirty.is_set():
                    self.gallery_dirty.clear()
                    await self.load_gallery()
                await self.sync_cameras()
        finally:
            for r in self.runners.values():
                r.stop_event.set()
            for t in tasks:
                t.cancel()
