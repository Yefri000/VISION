"""Administración de usuarios, permisos por rol y auditoría."""

import pytest
from fastapi.routing import APIRoute
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.conftest import create_user
from vision.audit.service import verify_chain
from vision.authz.catalog import ROLES
from vision.db.session import session_factory

PUBLIC = {"/api/auth/login", "/api/auth/challenge", "/api/health"}
SESSION_ONLY = {"/api/auth/me", "/api/auth/logout", "/api/auth/change-password"}


async def admin_client(make_client):
    admin = await create_user("admin")
    c = make_client()
    await c.login(admin.username)
    return admin, c


async def role_id(c, code: str) -> str:
    roles = (await c.get("/api/roles")).json()
    return next(r["id"] for r in roles if r["code"] == code)


def all_routes(routes):
    """Aplana los routers incluidos (FastAPI 0.165 los agrupa en `_IncludedRouter`)."""
    for r in routes:
        if hasattr(r, "original_router"):
            yield from all_routes(r.original_router.routes)
        else:
            yield r


def test_todo_endpoint_declara_permiso(app):
    """Un endpoint nuevo sin permiso declarado hace fallar esta prueba."""
    checked = 0
    for route in all_routes(app.routes):
        if not isinstance(route, APIRoute) or route.path in PUBLIC | SESSION_ONLY:
            continue
        checked += 1
        deps = [d.call for d in route.dependant.dependencies]
        assert any(hasattr(d, "required_permissions") for d in deps), f"{route.path} sin permiso"
    assert checked > 50, "la prueba no encontró los endpoints"


@pytest.mark.parametrize("role", list(ROLES))
async def test_matriz_de_roles_en_endpoints_de_usuarios(make_client, role):
    user = await create_user(role)
    c = make_client()
    await c.login(user.username)
    perms = set(ROLES[role][2])
    expect_view = 200 if "users.view" in perms else 403
    assert (await c.get("/api/users")).status_code == expect_view
    assert (await c.get("/api/roles")).status_code == expect_view
    create = await c.post("/api/users", json={
        "username": "x-intento", "email": "x@vision.example.com", "full_name": "Intento",
        "role_id": "00000000-0000-0000-0000-000000000000"})
    assert create.status_code in ((422,) if "users.manage" in perms else (403,))


async def test_crear_consultar_editar_usuario(make_client):
    _, c = await admin_client(make_client)
    rid = await role_id(c, "operator")
    r = await c.post("/api/users", json={
        "username": "Operador.Turno1", "email": "Turno1@Vision.example.com",
        "full_name": "  Operador   de turno  ", "role_id": rid})
    assert r.status_code == 201, r.text
    created = r.json()
    temp = created["temporary_password"]
    u = created["user"]
    assert u["username"] == "operador.turno1" and u["email"] == "turno1@vision.example.com"
    assert u["full_name"] == "Operador de turno" and u["must_change_password"] is True

    dup = await c.post("/api/users", json={
        "username": "operador.turno1", "email": "otro@vision.example.com", "full_name": "Otro", "role_id": rid})
    assert dup.status_code == 409 and dup.json()["detail"]["field"] == "username"

    listed = (await c.get("/api/users", params={"q": "turno", "role": "operator", "status": "active"})).json()
    assert [i["id"] for i in listed["items"]] == [u["id"]] and listed["total"] == 1

    edit = await c.patch(f"/api/users/{u['id']}", json={"full_name": "Operador nocturno"})
    assert edit.status_code == 200 and edit.json()["full_name"] == "Operador nocturno"

    new = make_client("10.20.30.40")
    assert (await new.login("operador.turno1", temp)).status_code == 200


async def test_validaciones_del_formulario(make_client):
    _, c = await admin_client(make_client)
    rid = await role_id(c, "operator")
    r = await c.post("/api/users", json={"username": "a", "email": "no-es-correo", "full_name": "X", "role_id": rid})
    assert r.status_code == 422
    fields = {e["field"] for e in r.json()["errors"]}
    assert {"username", "email", "full_name"} <= fields


async def test_desactivar_revoca_sesiones_e_impide_acceso(make_client):
    _, c = await admin_client(make_client)
    target = await create_user("operator")
    tc = make_client("10.1.1.1")
    await tc.login(target.username)
    r = await c.post(f"/api/users/{target.id}/disable")
    assert r.status_code == 200 and r.json()["status"] == "disabled"
    assert (await tc.get("/api/auth/me")).status_code == 401
    assert (await make_client("10.1.1.2").login(target.username)).status_code == 401
    assert (await c.post(f"/api/users/{target.id}/enable")).json()["status"] == "active"
    assert (await make_client("10.1.1.3").login(target.username)).status_code == 200


async def test_no_se_puede_desactivar_al_ultimo_administrador(make_client):
    async with session_factory()() as db, db.begin():
        await db.execute(text(
            "UPDATE users SET status = 'disabled' FROM roles "
            "WHERE users.role_id = roles.id AND roles.code = 'admin'"))
    admin, c = await admin_client(make_client)
    other = await create_user("admin")
    # Hay dos administradores activos: se puede desactivar uno.
    assert (await c.post(f"/api/users/{other.id}/disable")).status_code == 200
    # Ahora `admin` es el último: un segundo administrador (reactivado) no puede dejarlo sin otro.
    assert (await c.post(f"/api/users/{other.id}/enable")).status_code == 200
    oc = make_client("10.3.3.3")
    await oc.login(other.username)
    assert (await oc.post(f"/api/users/{admin.id}/disable")).status_code == 200
    last = await oc.post(f"/api/users/{other.id}/disable")
    assert last.status_code == 409  # no puede desactivarse a sí mismo
    # Rol: no puede quitarse el rol de administrador al último activo.
    rid = await role_id(oc, "auditor")
    third = await create_user("admin")
    tc = make_client("10.3.3.4")
    await tc.login(third.username)
    assert (await tc.post(f"/api/users/{other.id}/disable")).status_code == 200
    assert (await tc.patch(f"/api/users/{third.id}", json={"role_id": rid})).status_code == 409


async def test_restablecer_contrasena_muestra_temporal_y_revoca(make_client):
    _, c = await admin_client(make_client)
    target = await create_user("auditor")
    tc = make_client("10.4.4.4")
    await tc.login(target.username)
    r = await c.post(f"/api/users/{target.id}/reset-password")
    temp = r.json()["temporary_password"]
    assert r.status_code == 200 and len(temp) >= 12
    assert (await tc.get("/api/auth/me")).status_code == 401
    nc = make_client("10.4.4.5")
    assert (await nc.login(target.username, temp)).json()["must_change_password"] is True


async def test_eliminar_anonimiza_y_conserva_trazabilidad(make_client):
    _, c = await admin_client(make_client)
    target = await create_user("auditor")
    assert (await c.delete(f"/api/users/{target.id}")).status_code == 204
    assert (await c.get(f"/api/users/{target.id}")).status_code == 404
    assert (await make_client("10.5.5.5").login(target.username)).status_code == 401
    async with session_factory()() as db:
        row = (await db.execute(text(
            "SELECT details->>'username' FROM audit_log WHERE action='users.delete' AND entity_id=:i"),
            {"i": str(target.id)})).scalar_one()
    assert row == target.username


async def test_excepciones_de_permisos(make_client):
    _, c = await admin_client(make_client)
    target = await create_user("operator")
    r = await c.put(f"/api/users/{target.id}/permissions", json={"overrides": [
        {"permission": "reports.view", "effect": "grant", "reason": "Apoyo a informes mensuales"},
        {"permission": "monitoring.view", "effect": "deny", "reason": "Asignado a oficina"},
    ]})
    assert r.status_code == 200
    eff = set(r.json()["effective"])
    assert "reports.view" in eff and "monitoring.view" not in eff
    tc = make_client("10.6.6.6")
    me = (await tc.login(target.username)).json()
    assert "reports.view" in me["permissions"] and "monitoring.view" not in me["permissions"]


async def test_auditoria_integra_e_inmutable(make_client):
    await admin_client(make_client)
    async with session_factory()() as db:
        ok, bad = await verify_chain(db)
    assert ok, f"cadena rota en {bad}"
    async with session_factory()() as db:
        with pytest.raises(DBAPIError):
            await db.execute(text("UPDATE audit_log SET action = 'x' WHERE id = 1"))
    async with session_factory()() as db:
        with pytest.raises(DBAPIError):
            await db.execute(text("DELETE FROM audit_log"))
