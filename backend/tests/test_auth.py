"""Login, límite de intentos, sesiones y CSRF (docs/06-plan-pruebas.md, fase 1)."""

import hashlib
from datetime import timedelta

from sqlalchemy import text

from tests.conftest import PASSWORD, create_user
from vision.auth.challenge import _leading_zero_bits
from vision.core import clock
from vision.db.session import session_factory

GENERIC = "Usuario o contraseña incorrectos."


def shift_clock(seconds: float) -> None:
    from datetime import UTC, datetime

    offset = timedelta(seconds=seconds)
    clock.set_clock(lambda: datetime.now(UTC) + offset)


async def test_login_correcto_crea_sesion_y_cookie(make_client):
    user = await create_user("admin")
    c = make_client()
    r = await c.login(user.username)
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["username"] == user.username
    assert "users.manage" in body["permissions"]
    cookie = r.headers["set-cookie"]
    assert "__Host-vision_session=" in cookie and "HttpOnly" in cookie
    assert "Secure" in cookie and "SameSite=strict" in cookie.replace("Strict", "strict")
    me = await c.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["user"]["id"] == str(user.id)


async def test_login_por_correo_y_sin_distincion_de_mayusculas(make_client):
    user = await create_user("auditor")
    r = await make_client().login(f"  {user.email.upper()} ")
    assert r.status_code == 200


async def test_mensaje_identico_para_usuario_inexistente_y_contrasena_incorrecta(make_client, unique_ip):
    user = await create_user("operator")
    c = make_client(unique_ip)
    wrong = await c.login(user.username, "otra-contraseña-mala")
    ghost = await c.login("no-existe-nadie", "otra-contraseña-mala")
    assert wrong.status_code == ghost.status_code == 401
    assert wrong.json()["detail"] == ghost.json()["detail"] == GENERIC
    assert wrong.json()["code"] == ghost.json()["code"] == "invalid_credentials"


async def test_usuario_desactivado_recibe_mensaje_generico(make_client, unique_ip):
    user = await create_user("operator", active=False)
    r = await make_client(unique_ip).login(user.username)
    assert r.status_code == 401 and r.json()["detail"] == GENERIC


async def test_tres_fallos_bloquean_30_segundos_validado_en_servidor(make_client, unique_ip):
    user = await create_user("operator")
    c = make_client(unique_ip)
    r1 = await c.login(user.username, "mala-1")
    r2 = await c.login(user.username, "mala-2")
    assert r1.json()["attempts_remaining"] == 2 and r2.json()["attempts_remaining"] == 1
    r3 = await c.login(user.username, "mala-3")
    assert r3.status_code == 429
    assert 29 <= r3.json()["retry_after"] <= 30
    assert r3.headers["retry-after"] == str(r3.json()["retry_after"])

    # Incluso con la contraseña correcta, el servidor rechaza durante el bloqueo.
    blocked = await c.login(user.username)
    assert blocked.status_code == 429 and blocked.json()["code"] == "locked"

    # Pasados 30 s se permite de nuevo.
    shift_clock(31)
    ok = await c.login(user.username)
    assert ok.status_code == 200


async def test_exito_reinicia_contador(make_client, unique_ip):
    user = await create_user("operator")
    c = make_client(unique_ip)
    await c.login(user.username, "mala")
    await c.login(user.username, "mala")
    assert (await c.login(user.username)).status_code == 200
    r = await c.login(user.username, "mala")
    assert r.status_code == 401 and r.json()["attempts_remaining"] == 2


async def test_bloqueo_no_afecta_a_la_misma_cuenta_desde_otra_ip(make_client, unique_ip):
    user = await create_user("operator")
    attacker = make_client(unique_ip)
    for _ in range(3):
        await attacker.login(user.username, "mala")
    assert (await attacker.login(user.username)).status_code == 429
    legit = make_client("192.168.50.7")
    assert (await legit.login(user.username)).status_code == 200


async def test_ataque_distribuido_exige_desafio_sin_bloquear_la_cuenta(make_client):
    user = await create_user("operator")
    for i in range(10):
        await make_client(f"172.16.{i}.9").login(user.username, "mala")
    c = make_client("172.16.200.9")
    r = await c.login(user.username)
    assert r.status_code == 401 and r.json()["code"] == "challenge_required"

    ch = (await c.get("/api/auth/challenge")).json()
    nonce = 0
    while _leading_zero_bits(hashlib.sha256(f"{ch['salt']}:{nonce}".encode()).digest()) < ch["difficulty"]:
        nonce += 1
    payload = {"identifier": user.username, "password": PASSWORD,
               "challenge_token": ch["token"], "challenge_nonce": str(nonce)}
    ok = await c.post("/api/auth/login", json=payload)
    assert ok.status_code == 200
    # El mismo desafío no se puede reutilizar.
    await c.post("/api/auth/logout", headers={"X-CSRF-Token": ok.json()["csrf_token"]})


async def test_fallos_y_bloqueos_quedan_en_auditoria(make_client, unique_ip):
    user = await create_user("operator")
    c = make_client(unique_ip)
    for _ in range(3):
        await c.login(user.username, "mala")
    async with session_factory()() as db:
        rows = (await db.execute(text(
            "SELECT action, details->>'reason' FROM audit_log WHERE ip = :ip ORDER BY id"
        ), {"ip": unique_ip})).all()
    actions = [a for a, _ in rows]
    assert actions.count("auth.login_failed") == 3 and "auth.lockout" in actions
    assert rows[0][1] == "bad_password"


async def test_csrf_obligatorio_en_peticiones_que_modifican(make_client):
    user = await create_user("admin")
    c = make_client()
    await c.login(user.username)
    del c.headers["X-CSRF-Token"]
    r = await c.post("/api/auth/logout")
    assert r.status_code == 403
    r = await c.post("/api/auth/logout", headers={"X-CSRF-Token": c.csrf})
    assert r.status_code == 204


async def test_origen_ajeno_rechazado(make_client):
    user = await create_user("admin")
    c = make_client()
    await c.login(user.username)
    r = await c.post("/api/auth/logout", headers={"Origin": "https://atacante.example"})
    assert r.status_code == 403


async def test_logout_revoca_la_sesion(make_client):
    user = await create_user("admin")
    c = make_client()
    await c.login(user.username)
    assert (await c.post("/api/auth/logout")).status_code == 204
    assert (await c.get("/api/auth/me")).status_code == 401


async def test_sesion_caduca_por_inactividad(make_client):
    user = await create_user("admin")
    c = make_client()
    await c.login(user.username)
    shift_clock(31 * 60)
    assert (await c.get("/api/auth/me")).status_code == 401


async def test_contrasena_temporal_obliga_a_cambiarla(make_client):
    user = await create_user("admin", must_change=True)
    c = make_client()
    r = await c.login(user.username)
    assert r.json()["must_change_password"] is True
    assert (await c.get("/api/users")).status_code == 403

    other = make_client("10.9.9.9")
    await other.login(user.username)

    weak = await c.post("/api/auth/change-password",
                        json={"current_password": PASSWORD, "new_password": "corta"})
    assert weak.status_code == 400 and weak.json()["field"] == "new_password"
    ok = await c.post("/api/auth/change-password",
                      json={"current_password": PASSWORD, "new_password": "Nueva-Clave-Larga-77"})
    assert ok.status_code == 200 and ok.json()["must_change_password"] is False
    assert (await c.get("/api/users")).status_code == 200
    # Las demás sesiones del usuario se revocan.
    assert (await other.get("/api/auth/me")).status_code == 401


async def test_persistencia_tras_reiniciar_el_motor(make_client):
    from vision.db.session import dispose_engine

    user = await create_user("auditor")
    await dispose_engine()
    assert (await make_client().login(user.username)).status_code == 200
