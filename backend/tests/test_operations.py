"""Fases 2–6: personas, residentes, reglas de movimientos, alertas, dashboard, reportes, retención y tracker."""

import uuid
from datetime import UTC, datetime, timedelta

import cv2
import numpy as np
import pytest
from sqlalchemy import select, text

from tests.conftest import create_user
from vision.core.timeutil import tz
from vision.db.session import session_factory
from vision.maintenance.retention import run_retention
from vision.modules.operations.models import EvidenceFile, Movement
from vision.storage import files
from vision.vision_engine.tracker import Line, Tracker, Vote, decide


async def client_for(make_client, role: str):
    u = await create_user(role)
    c = make_client(f"10.77.{uuid.uuid4().int % 250}.{uuid.uuid4().int % 250}")
    assert (await c.login(u.username)).status_code == 200
    return c


async def categories(c) -> dict[str, str]:
    return {x["code"]: x["id"] for x in (await c.get("/api/person-categories")).json()}


def doc() -> str:
    return str(uuid.uuid4().int)[:8]


async def new_person(c, cat: str, **extra) -> dict:
    cats = await categories(c)
    r = await c.post("/api/persons", json={"first_names": "Ana", "last_names": f"Prueba {uuid.uuid4().hex[:5]}",
                                           "document_type": "ci", "document_number": extra.pop("doc", doc()),
                                           "category_id": cats[cat], **extra})
    assert r.status_code == 201, r.text
    return r.json()


async def new_point(c) -> str:
    r = await c.post("/api/access-points", json={"code": f"P{uuid.uuid4().hex[:6]}", "name": "Puerta principal",
                                                 "type": "pedestrian"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


# --- Personas ------------------------------------------------------------------------------------

async def test_documento_cifrado_enmascarado_y_acceso_auditado(make_client):
    c = await client_for(make_client, "admin")
    number = "LP" + doc()
    p = await new_person(c, "staff", doc=number)
    assert p["document_masked"] == "•••" + number[-4:]
    async with session_factory()() as db:
        raw = (await db.execute(text("SELECT document_number_enc FROM persons WHERE id = :i"), {"i": p["id"]})).scalar()
    assert number.encode() not in bytes(raw)
    r = await c.get(f"/api/persons/{p['id']}/document")
    assert r.json()["document_number"] == number
    async with session_factory()() as db:
        n = (await db.execute(text("SELECT count(*) FROM audit_log WHERE action = 'persons.view_sensitive' "
                                   "AND entity_id = :i"), {"i": p["id"]})).scalar()
    assert n == 1
    # Búsqueda exacta por documento sin descifrar.
    found = (await c.get("/api/persons", params={"q": number})).json()
    assert [x["id"] for x in found["items"]] == [p["id"]]
    dup = await c.post("/api/persons", json={"first_names": "Otro", "last_names": "X", "document_type": "ci",
                                             "document_number": number.lower(), "category_id": p["category"]["id"]})
    assert dup.status_code == 409


async def test_operador_no_ve_documento(make_client):
    admin = await client_for(make_client, "admin")
    p = await new_person(admin, "staff")
    op = await client_for(make_client, "operator")
    assert (await op.get(f"/api/persons/{p['id']}")).status_code == 200
    assert (await op.get(f"/api/persons/{p['id']}/document")).status_code == 403
    assert (await op.post("/api/persons", json={})).status_code in (403, 422)


async def test_foto_sin_rostro_rechazada(make_client):
    c = await client_for(make_client, "admin")
    p = await new_person(c, "staff")
    img = np.tile(np.linspace(0, 255, 320, dtype=np.uint8), (240, 1))
    ok, buf = cv2.imencode(".png", cv2.cvtColor(img, cv2.COLOR_GRAY2BGR))
    r = await c.post(f"/api/persons/{p['id']}/photos", files={"file": ("x.png", buf.tobytes(), "image/png")})
    assert r.status_code == 422 and "rostro" in r.json()["detail"]
    bad = await c.post(f"/api/persons/{p['id']}/photos", files={"file": ("x.jpg", b"no es imagen", "image/jpeg")})
    assert bad.status_code == 422


async def test_estado_requiere_motivo(make_client):
    c = await client_for(make_client, "admin")
    p = await new_person(c, "staff")
    assert (await c.post(f"/api/persons/{p['id']}/status", json={"status": "suspended"})).status_code == 422
    r = await c.post(f"/api/persons/{p['id']}/status", json={"status": "suspended", "reason": "Sanción disciplinaria"})
    assert r.json()["status"] == "suspended"


async def test_unidades_grupos_y_asignacion(make_client):
    c = await client_for(make_client, "admin")
    u = (await c.post("/api/units", json={"code": f"U{uuid.uuid4().hex[:5]}", "name": "Batallón de prueba"})).json()
    g1 = (await c.post("/api/groups", json={"unit_id": u["id"], "name": "Sección A", "academic_year": 1})).json()
    g2 = (await c.post("/api/groups", json={"unit_id": u["id"], "name": "Sección B", "academic_year": 2})).json()
    dup = await c.post("/api/groups", json={"unit_id": u["id"], "name": "Sección A", "academic_year": 1})
    assert dup.status_code == 409
    r = await new_person(c, "resident")
    assert (await c.put(f"/api/persons/{r['id']}/assignment", json={"group_id": g1["id"]})).json()["group"]["id"] == g1["id"]
    moved = (await c.put(f"/api/persons/{r['id']}/assignment", json={"group_id": g2["id"]})).json()
    assert moved["group"]["academic_year"] == 2
    hist = (await c.get(f"/api/persons/{r['id']}/assignments")).json()
    assert len(hist) == 2 and hist[0]["valid_to"] is None
    by_year = (await c.get("/api/persons", params={"unit_id": u["id"], "academic_year": 2})).json()
    assert [x["id"] for x in by_year["items"]] == [r["id"]]
    units = {x["id"]: x for x in (await c.get("/api/units")).json()}
    assert units[u["id"]]["residents"] == 1
    staff = await new_person(c, "staff")
    assert (await c.put(f"/api/persons/{staff['id']}/assignment", json={"group_id": g1["id"]})).status_code == 422


# --- Movimientos y autorización --------------------------------------------------------------------

async def test_reglas_de_movimiento_presencia_y_alertas(make_client):
    c = await client_for(make_client, "admin")
    point = await new_point(c)
    staff = await new_person(c, "staff")
    r = await c.post("/api/movements", json={"person_id": staff["id"], "direction": "in", "access_point_id": point,
                                             "note": "Registro de prueba"})
    assert r.status_code == 201 and r.json()["authorization_result"] == "authorized"
    assert (await c.get(f"/api/persons/{staff['id']}")).json()["inside"] is True
    # Antiduplicado: misma persona, punto y dirección dentro del intervalo.
    again = await c.post("/api/movements", json={"person_id": staff["id"], "direction": "in", "access_point_id": point,
                                                 "note": "Repetido"})
    assert again.status_code == 409
    out = await c.post("/api/movements", json={"person_id": staff["id"], "direction": "out", "access_point_id": point,
                                               "note": "Salida"})
    assert out.json()["authorization_result"] == "not_evaluated"
    assert (await c.get(f"/api/persons/{staff['id']}")).json()["inside"] is False

    susp = await new_person(c, "staff")
    await c.post(f"/api/persons/{susp['id']}/status", json={"status": "suspended", "reason": "Prueba"})
    denied = await c.post("/api/movements", json={"person_id": susp["id"], "direction": "in", "access_point_id": point,
                                                  "note": "Intento"})
    assert denied.json()["authorization_result"] == "denied"
    alerts = (await c.get("/api/alerts", params={"state": "pending", "type": "suspended_person"})).json()["items"]
    assert any(a["person_id"] == susp["id"] for a in alerts)


async def test_visitante_requiere_autorizacion_vigente(make_client):
    c = await client_for(make_client, "admin")
    point, other_point = await new_point(c), await new_point(c)
    host = await new_person(c, "staff")
    v = (await c.post("/api/visitors", json={"first_names": "Visita", "last_names": "Prueba", "document_type": "ci",
                                             "document_number": doc()})).json()
    assert v["category"]["is_visitor"]
    no_auth = await c.post("/api/movements", json={"person_id": v["id"], "direction": "in", "access_point_id": point,
                                                   "note": "Sin autorización"})
    assert no_auth.json()["authorization_result"] == "denied"
    now = datetime.now(UTC)
    a = await c.post("/api/visit-authorizations", json={
        "visitor_person_id": v["id"], "host_person_id": host["id"], "reason": "Reunión de coordinación",
        "valid_from": (now - timedelta(hours=1)).isoformat(), "valid_until": (now + timedelta(hours=2)).isoformat(),
        "access_point_ids": [point]})
    assert a.status_code == 201 and a.json()["status"] == "active"
    wrong = await c.post("/api/movements", json={"person_id": v["id"], "direction": "in", "access_point_id": other_point,
                                                 "note": "Otro punto"})
    assert wrong.json()["authorization_result"] == "denied"
    ok = await c.post("/api/movements", json={"person_id": v["id"], "direction": "in", "access_point_id": point,
                                              "note": "Punto autorizado"})
    assert ok.status_code == 201 and ok.json()["authorization_result"] == "authorized"
    rev = await c.post(f"/api/visit-authorizations/{a.json()['id']}/revoke", json={"reason": "Visita cancelada"})
    assert rev.json()["status"] == "revoked"


async def test_alertas_flujo_de_atencion(make_client):
    c = await client_for(make_client, "admin")
    point = await new_point(c)
    p = await new_person(c, "staff")
    await c.post(f"/api/persons/{p['id']}/status", json={"status": "inactive", "reason": "Baja"})
    await c.post("/api/movements", json={"person_id": p["id"], "direction": "in", "access_point_id": point, "note": "Registro de prueba"})
    alert = next(a for a in (await c.get("/api/alerts", params={"type": "inactive_person"})).json()["items"]
                 if a["person_id"] == p["id"])
    aid = alert["id"]
    assert (await c.post(f"/api/alerts/{aid}/actions", json={"action": "resolve"})).status_code == 422
    ack = await c.post(f"/api/alerts/{aid}/actions", json={"action": "acknowledge"})
    assert ack.json()["status"] == "acknowledged" and ack.json()["assigned_to"] is not None
    done = await c.post(f"/api/alerts/{aid}/actions", json={"action": "resolve", "comment": "Persona orientada"})
    assert done.json()["status"] == "resolved" and len(done.json()["actions"]) == 2
    assert (await c.post(f"/api/alerts/{aid}/actions", json={"action": "acknowledge"})).status_code == 409


async def test_dashboard_con_datos_reales(make_client):
    c = await client_for(make_client, "admin")
    before = (await c.get("/api/dashboard")).json()
    point = await new_point(c)
    p = await new_person(c, "resident")
    await c.post("/api/movements", json={"person_id": p["id"], "direction": "in", "access_point_id": point, "note": "Registro de prueba"})
    after = (await c.get("/api/dashboard")).json()
    assert after["entries_today"] == before["entries_today"] + 1
    assert after["residents_active"] == before["residents_active"] + 1
    assert after["inside"] == before["inside"] + 1
    assert len(after["hourly"]) == 24 and len(after["daily"]) == 7


async def test_configuracion_valida_limites(make_client):
    c = await client_for(make_client, "admin")
    bad = await c.put("/api/settings", json={"recognition.identify_threshold": 5})
    assert bad.status_code == 422
    crossed = await c.put("/api/settings", json={"recognition.uncertain_threshold": 0.6, "recognition.identify_threshold": 0.5})
    assert crossed.status_code == 422
    ok = await c.put("/api/settings", json={"movements.dedupe_seconds": 90})
    assert next(s for s in ok.json() if s["key"] == "movements.dedupe_seconds")["value"] == 90
    await c.put("/api/settings", json={"movements.dedupe_seconds": 60})


# --- Reportes --------------------------------------------------------------------------------------

@pytest.mark.parametrize("fmt,mime,magic", [("csv", "text/csv", b"\xef\xbb\xbf"), ("xlsx", "spreadsheetml", b"PK"),
                                            ("pdf", "application/pdf", b"%PDF")])
async def test_reportes_en_tres_formatos(make_client, fmt, mime, magic):
    c = await client_for(make_client, "admin")
    point = await new_point(c)
    p = await new_person(c, "staff")
    await c.post("/api/movements", json={"person_id": p["id"], "direction": "in", "access_point_id": point, "note": "Registro de prueba"})
    r = await c.get("/api/reports/movements", params={"fmt": fmt, "period": "daily"})
    assert r.status_code == 200 and mime in r.headers["content-type"] and r.content.startswith(magic)
    for kind in ("access_points", "unknowns", "alerts", "cameras", "summary", "audit"):
        assert (await c.get(f"/api/reports/{kind}", params={"fmt": fmt, "period": "weekly"})).status_code == 200


async def test_reporte_respeta_permisos(make_client):
    op = await client_for(make_client, "operator")
    assert (await op.get("/api/reports/movements", params={"period": "daily"})).status_code == 403
    gest = await client_for(make_client, "management")
    assert (await gest.get("/api/reports/audit", params={"period": "daily"})).status_code == 403


# --- Retención de tres meses -----------------------------------------------------------------------

async def test_vencimiento_individual_por_calendario():
    async with session_factory()() as db:
        def at(y, m, d):
            return datetime(y, m, d, 10, 30, tzinfo=tz())
        for created, expected in [(at(2026, 12, 15), at(2027, 3, 15)), (at(2026, 11, 30), at(2027, 2, 28)),
                                  (at(2027, 5, 31), at(2027, 8, 31))]:
            row = (await db.execute(text(
                "INSERT INTO camera_status_events (id, camera_id, status, created_at) "
                "SELECT :i, id, 'online', :c FROM cameras LIMIT 1 RETURNING expires_at"), {"i": uuid.uuid4(), "c": created})).scalar()
            if row is not None:
                assert row == expected
        await db.rollback()
        # Sin cámaras en la BD de prueba, se verifica con una evidencia (misma función de trigger).
        r = (await db.execute(text(
            "INSERT INTO evidence_files (id, storage_key, sha256, mime, size_bytes, kind, created_at) "
            "VALUES (:i, :k, 'x', 'image/jpeg', 1, 'face_crop', :c) RETURNING expires_at"),
            {"i": uuid.uuid4(), "k": f"t/{uuid.uuid4()}", "c": at(2026, 11, 30)})).scalar()
        assert r == at(2027, 2, 28)
        # La fecha de vencimiento no se puede modificar.
        r2 = (await db.execute(text("UPDATE evidence_files SET expires_at = now() + interval '10 years' "
                                    "WHERE storage_key LIKE 't/%' RETURNING expires_at"))).scalars().all()
        assert all(x == at(2027, 2, 28) for x in r2)
        await db.rollback()


async def test_depuracion_borra_solo_lo_vencido_y_sus_archivos(make_client):
    c = await client_for(make_client, "admin")
    point = await new_point(c)
    p = await new_person(c, "staff")
    old_key, _ = files.save("evidence", b"viejo", "jpg", datetime(2026, 1, 1))
    new_key, _ = files.save("evidence", b"nuevo", "jpg", datetime.now())
    long_ago = datetime.now(UTC) - timedelta(days=100)
    async with session_factory()() as db, db.begin():
        old_ev = EvidenceFile(storage_key=old_key, sha256="x", mime="image/jpeg", size_bytes=5, kind="face_crop",
                              created_at=long_ago)
        new_ev = EvidenceFile(storage_key=new_key, sha256="y", mime="image/jpeg", size_bytes=5, kind="face_crop")
        db.add_all([old_ev, new_ev])
        await db.flush()
        base = dict(person_id=uuid.UUID(p["id"]), direction="in", access_point_id=uuid.UUID(point),
                    identification_result="identified", authorization_result="authorized", source="manual")
        old_mv = Movement(**base, occurred_at=long_ago, created_at=long_ago, evidence_id=old_ev.id)
        new_mv = Movement(**base, occurred_at=datetime.now(UTC), evidence_id=new_ev.id)
        db.add_all([old_mv, new_mv])
    run = await run_retention()
    assert run.status == "success", run.errors
    async with session_factory()() as db:
        ids = set((await db.execute(select(Movement.id).where(Movement.id.in_([old_mv.id, new_mv.id])))).scalars())
        evs = set((await db.execute(select(EvidenceFile.id).where(EvidenceFile.id.in_([old_ev.id, new_ev.id])))).scalars())
    assert ids == {new_mv.id} and evs == {new_ev.id}
    assert not files.path_for(old_key).exists() and files.path_for(new_key).exists()
    assert run.counts["movements"] >= 1 and run.files_deleted >= 1
    runs = (await c.get("/api/maintenance/runs")).json()
    assert runs[0]["status"] == "success"


async def test_huérfanos_se_eliminan():
    key, _ = files.save("evidence", b"huerfano", "jpg", datetime(2026, 1, 2))
    run = await run_retention(orphan_age=timedelta(seconds=0))
    assert run.counts["orphans_found"] >= 1
    assert not files.path_for(key).exists()


# --- Seguimiento y cruce de línea (sin cámara) --------------------------------------------------------

def walk(tracker: Tracker, ys: list[float], t0: float = 0.0):
    tr = None
    for i, y in enumerate(ys):
        matched, _ = tracker.update([(260, y * 480 - 160, 160, 160)], t0 + i * 0.1, (640, 480))
        tr = matched[0][0]
    return tr


def test_cruce_completo_genera_direccion():
    line = Line((0.0, 0.5), (1.0, 0.5), entry="right")  # entrar = pasar hacia abajo
    tk = Tracker(line)
    tr = walk(tk, [0.3, 0.4, 0.45, 0.55, 0.65])
    assert tk.crossing(tr) == "in"
    tr.emitted_side = tr.current_side
    assert tk.crossing(tr) is None  # no se emite dos veces


def test_acercarse_y_retirarse_no_es_cruce():
    tk = Tracker(Line((0.0, 0.5), (1.0, 0.5), entry="right"))
    tr = walk(tk, [0.2, 0.35, 0.45, 0.48, 0.4, 0.25])
    assert tk.crossing(tr) is None


def test_salida_en_sentido_contrario():
    tk = Tracker(Line((0.0, 0.5), (1.0, 0.5), entry="right"))
    assert tk.crossing(walk(tk, [0.7, 0.6, 0.45, 0.3])) == "out"


def test_dos_rostros_simultaneos_se_siguen_por_separado():
    tk = Tracker(Line((0.0, 0.5), (1.0, 0.5), entry="right"))
    for i in range(5):
        tk.update([(50, 100 + i * 10, 60, 60), (500, 100 + i * 10, 60, 60)], i * 0.1, (640, 480))
    assert len(tk.tracks) == 2 and all(t.frames == 5 for t in tk.tracks)


def test_decision_por_votos():
    a, b = uuid.uuid4(), uuid.uuid4()
    assert decide([Vote(a, 0.6, 0.2)] * 4, 0.42, 0.33).result == "identified"
    assert decide([Vote(a, 0.38, 0.2)] * 4, 0.42, 0.33).result == "uncertain"
    assert decide([Vote(None, 0.2, 0.1)] * 4, 0.42, 0.33).result == "unknown"
    # Dos personas casi igual de parecidas: no se identifica.
    assert decide([Vote(a, 0.5, 0.49)] * 4, 0.42, 0.33).result == "uncertain"
    mixed = [Vote(a, 0.6, 0.2), Vote(b, 0.55, 0.3), Vote(a, 0.62, 0.2)]
    d = decide(mixed, 0.42, 0.33)
    assert d.person_id == a


# --- Servicio de visión: persistencia de eventos y estado de cámaras ---------------------------------

async def _camera(c, point: str) -> str:
    r = await c.post("/api/cameras", json={"name": "Cámara de prueba", "access_point_id": point, "kind": "rtsp",
                                           "source": "rtsp://usuario:secreto@10.0.0.9:554/s1"})
    assert r.status_code == 201, r.text
    assert "secreto" not in r.text and r.json()["source_display"] == "rtsp://10.0.0.9:554/s1"
    return r.json()["id"]


async def test_estado_de_camara_genera_y_cierra_alerta(make_client):
    from vision.modules.operations.health import set_camera_status

    c = await client_for(make_client, "admin")
    cid = uuid.UUID(await _camera(c, await new_point(c)))
    async with session_factory()() as db, db.begin():
        await set_camera_status(db, cid, True, None)
    async with session_factory()() as db, db.begin():
        await set_camera_status(db, cid, False, "Sin señal")
    alerts = (await c.get("/api/alerts", params={"type": "camera_offline", "state": "pending"})).json()["items"]
    assert any(a["camera_name"] == "Cámara de prueba" for a in alerts)
    async with session_factory()() as db, db.begin():
        await set_camera_status(db, cid, True, None)
    pending = (await c.get("/api/alerts", params={"type": "camera_offline", "state": "pending"})).json()["items"]
    assert not any(a["camera_name"] == "Cámara de prueba" for a in pending)


async def test_evento_de_cruce_crea_reconocimiento_movimiento_y_revision(make_client):
    from vision.vision_engine.tracker import Line as TLine
    from vision.vision_engine.worker import CamConfig, VisionService

    c = await client_for(make_client, "admin")
    point = await new_point(c)
    cid = uuid.UUID(await _camera(c, point))
    p = await new_person(c, "staff")
    svc = VisionService()
    svc.configs[cid] = CamConfig(cid, "Cámara de prueba", None, "", 8, TLine((0, .5), (1, .5), "right"), uuid.UUID(point))
    base = dict(kind="track", camera_id=cid, first=0.0, last=2.0, frames=12, votes=6, quality=0.7, crop=b"\xff\xd8jpeg",
                crossed=True, direction="in", at=datetime.now(UTC))
    await svc.handle(dict(base, ref="t-ok", result="identified", person_id=uuid.UUID(p["id"]), similarity=0.61))
    mv = (await c.get("/api/movements", params={"person_id": p["id"]})).json()["items"]
    assert len(mv) == 1 and mv[0]["authorization_result"] == "authorized" and mv[0]["evidence_id"]
    assert (await c.get(f"/api/persons/{p['id']}")).json()["inside"] is True
    # Coincidencia incierta: movimiento sin evaluar + alerta + revisión pendiente; al confirmar, se autoriza.
    other = await new_person(c, "staff")
    await svc.handle(dict(base, ref="t-dudoso", result="uncertain", person_id=uuid.UUID(other["id"]), similarity=0.36,
                      at=datetime.now(UTC) + timedelta(seconds=1)))
    pending = (await c.get("/api/recognition-events", params={"review": "pending"})).json()["items"]
    ev = next(e for e in pending if e["candidate_person_id"] == other["id"])
    r = await c.post(f"/api/recognition-events/{ev['id']}/review", json={"decision": "confirm"})
    assert r.status_code == 200
    mv2 = (await c.get("/api/movements", params={"person_id": other["id"]})).json()["items"]
    assert mv2[0]["authorization_result"] == "authorized"
    # Desconocido que cruza: denegado y alerta de persona desconocida.
    await svc.handle(dict(base, ref="t-x", result="unknown", person_id=None, similarity=0.1,
                      at=datetime.now(UTC) + timedelta(seconds=2)))
    unknown = (await c.get("/api/alerts", params={"type": "unknown_person", "state": "pending"})).json()["items"]
    assert unknown


async def test_modo_deteccion_no_repite_alertas_de_desconocidos(make_client):
    from vision.vision_engine.tracker import Line as TLine
    from vision.vision_engine.worker import CamConfig, VisionService

    c = await client_for(make_client, "admin")
    point = await new_point(c)
    cid = uuid.UUID(await _camera(c, point))
    r = await c.get("/api/cameras")
    assert next(x for x in r.json() if x["id"] == str(cid))["trigger_mode"] == "line"
    svc = VisionService()
    svc.configs[cid] = CamConfig(cid, "Webcam", None, "", 8, TLine((0, .5), (1, .5), "right"), uuid.UUID(point),
                                 "detection")
    base = dict(kind="track", camera_id=cid, first=0.0, last=2.0, frames=12, votes=6, quality=0.7, crop=b"",
                crossed=True, direction="in", result="unknown", person_id=None, similarity=0.1)
    now = datetime.now(UTC)
    for i in range(3):  # el mismo desconocido parpadea frente a la cámara
        await svc.handle(dict(base, ref=f"t-{i}", at=now + timedelta(seconds=i)))
    alerts = (await c.get("/api/alerts", params={"type": "unknown_person", "camera_id": str(cid)})).json()["items"]
    mine = [a for a in alerts if a.get("camera_id") in (None, str(cid))]
    async with session_factory()() as db:
        n_mv = (await db.execute(select(Movement).where(Movement.camera_id == cid))).scalars().all()
        n_ev = (await db.execute(text("SELECT count(*) FROM recognition_events WHERE camera_id = :c"),
                                 {"c": cid})).scalar()
    assert len(n_mv) == 1 and n_ev == 3 and mine


async def test_eliminar_persona_conserva_historial(make_client):
    c = await client_for(make_client, "admin")
    p = await new_person(c, "staff")
    point = await new_point(c)
    r = await c.post("/api/movements", json={"person_id": p["id"], "direction": "in", "access_point_id": point,
                                             "note": "prueba"})
    assert r.status_code in (200, 201), r.text
    assert (await c.delete(f"/api/persons/{p['id']}")).status_code == 204
    assert (await c.get(f"/api/persons/{p['id']}")).status_code == 404
    async with session_factory()() as db:
        mv = (await db.execute(select(Movement).where(Movement.access_point_id == uuid.UUID(point)))).scalars().all()
        logged = (await db.execute(text("SELECT count(*) FROM audit_log WHERE action = 'persons.delete' "
                                        "AND entity_id = :i"), {"i": p["id"]})).scalar()
    assert len(mv) == 1 and mv[0].person_id is None and logged == 1


async def test_solo_administrador_elimina_personas(make_client):
    admin = await client_for(make_client, "admin")
    p = await new_person(admin, "staff")
    for role in ("supervisor", "operator"):
        other = await client_for(make_client, role)
        assert (await other.delete(f"/api/persons/{p['id']}")).status_code == 403


async def test_eliminar_unidad_y_grupo_solo_sin_uso(make_client):
    c = await client_for(make_client, "admin")
    u = (await c.post("/api/units", json={"code": f"U{uuid.uuid4().hex[:5]}", "name": "Batallón de prueba"})).json()
    g = (await c.post("/api/groups", json={"unit_id": u["id"], "name": "Grupo A", "academic_year": 1})).json()
    p = await new_person(c, "resident")
    assert (await c.put(f"/api/persons/{p['id']}/assignment", json={"group_id": g["id"]})).status_code == 200
    assert (await c.delete(f"/api/units/{u['id']}")).status_code == 409  # tiene grupos
    r = await c.delete(f"/api/groups/{g['id']}")
    assert r.status_code == 409 and "residente" in r.text  # tiene un residente asignado
    assert (await c.delete(f"/api/persons/{p['id']}/assignment")).status_code == 200
    assert (await c.delete(f"/api/groups/{g['id']}")).status_code == 204  # solo historial: se elimina
    assert (await c.delete(f"/api/units/{u['id']}")).status_code == 204
    assert all(x["id"] != u["id"] for x in (await c.get("/api/units")).json())


async def test_eliminar_camara_y_punto_de_acceso(make_client):
    c = await client_for(make_client, "admin")
    point = await new_point(c)
    cid = await _camera(c, point)
    r = await c.delete(f"/api/access-points/{point}")
    assert r.status_code == 409 and "cámara" in r.text
    assert (await c.delete(f"/api/cameras/{cid}")).status_code == 204
    assert all(x["id"] != cid for x in (await c.get("/api/cameras")).json())
    assert (await c.delete(f"/api/access-points/{point}")).status_code == 204
    # Con movimientos registrados no se elimina: se desactiva.
    point2 = await new_point(c)
    p = await new_person(c, "staff")
    await c.post("/api/movements", json={"person_id": p["id"], "direction": "in", "access_point_id": point2,
                                         "note": "prueba"})
    r = await c.delete(f"/api/access-points/{point2}")
    assert r.status_code == 409 and "Desactívalo" in r.text


async def test_operador_no_elimina_unidades_ni_puntos(make_client):
    admin = await client_for(make_client, "admin")
    u = (await admin.post("/api/units", json={"code": f"U{uuid.uuid4().hex[:5]}", "name": "Unidad"})).json()
    point = await new_point(admin)
    op = await client_for(make_client, "operator")
    assert (await op.delete(f"/api/units/{u['id']}")).status_code == 403
    assert (await op.delete(f"/api/access-points/{point}")).status_code == 403


async def test_no_se_registra_dos_veces_la_misma_webcam(make_client):
    c = await client_for(make_client, "admin")
    point = await new_point(c)
    idx = str(50 + uuid.uuid4().int % 40)  # índice libre en la base de pruebas
    body = {"name": "Webcam A", "access_point_id": point, "kind": "usb", "source": idx}
    first = await c.post("/api/cameras", json=body)
    assert first.status_code == 201, first.text
    r = await c.post("/api/cameras", json={**body, "name": "Webcam B"})
    assert r.status_code == 409 and "Webcam A" in r.text
    # Editar la misma cámara sin cambiar el número sí está permitido.
    r = await c.patch(f"/api/cameras/{first.json()['id']}", json={**body, "location": "Mesa"})
    assert r.status_code == 200, r.text
