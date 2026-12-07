"""Comandos de administración del servidor.

  vision seed                         Sincroniza el catálogo de permisos y los roles del sistema.
  vision create-admin USUARIO CORREO "NOMBRE COMPLETO"
                                      Crea un administrador con contraseña temporal (se muestra una vez).
  vision verify-audit                 Verifica la integridad de la cadena de auditoría.
  vision retention-now                Ejecuta ahora la depuración de registros vencidos (p. ej. tras restaurar).
  vision make-cert NOMBRE [NOMBRE…]   Crea una CA interna y un certificado HTTPS para esos nombres o IP.
"""

import argparse
import asyncio
import sys

from sqlalchemy import delete, select

import vision.db.models  # noqa: F401  (registra todas las tablas)
from vision.audit import service as audit
from vision.audit.service import Actor
from vision.authz.catalog import ADMIN_ROLE, PERMISSIONS, ROLES
from vision.core.security import generate_temporary_password, hash_password
from vision.db.session import dispose_engine, session_factory
from vision.modules.identity.models import Permission, Role, RolePermission, User, UserStatus
from vision.modules.persons.models import PersonCategory

CATEGORIES = [
    # code, nombre, requiere unidad, es visitante (D-07: categorías definitivas pendientes)
    ("resident", "Residente", True, False),
    ("staff", "Personal", False, False),
    ("visitor", "Visitante", False, True),
]

SYSTEM = Actor(None, "sistema")


async def seed() -> None:
    async with session_factory()() as db, db.begin():
        existing = {p.code: p for p in (await db.execute(select(Permission))).scalars()}
        for p in PERMISSIONS:
            row = existing.get(p.code)
            if row is None:
                db.add(Permission(code=p.code, module=p.module, description=p.description, is_sensitive=p.sensitive))
            else:
                row.module, row.description, row.is_sensitive = p.module, p.description, p.sensitive
        await db.flush()
        perms = {p.code: p for p in (await db.execute(select(Permission))).scalars()}
        roles = {r.code: r for r in (await db.execute(select(Role))).scalars()}
        for code, (name, desc, granted) in ROLES.items():
            role = roles.get(code)
            if role is None:
                role = Role(code=code, name=name, description=desc, is_system=True)
                db.add(role)
                await db.flush()
            else:
                role.name, role.description = name, desc
            await db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
            for c in sorted(granted):
                db.add(RolePermission(role_id=role.id, permission_id=perms[c].id))
        cats = {c.code: c for c in (await db.execute(select(PersonCategory))).scalars()}
        for code, name, requires_unit, is_visitor in CATEGORIES:
            c = cats.get(code)
            if c is None:
                db.add(PersonCategory(code=code, name=name, requires_unit=requires_unit, is_visitor=is_visitor))
            else:
                c.name, c.requires_unit, c.is_visitor = name, requires_unit, is_visitor
        await audit.record(db, SYSTEM, "system.seed", details={"permissions": len(PERMISSIONS), "roles": len(ROLES)})
    print(f"Catálogo sincronizado: {len(PERMISSIONS)} permisos, {len(ROLES)} roles.")


async def create_admin(username: str, email: str, full_name: str) -> None:
    async with session_factory()() as db, db.begin():
        role = (await db.execute(select(Role).where(Role.code == ADMIN_ROLE))).scalar_one_or_none()
        if role is None:
            sys.exit("Ejecuta primero: vision seed")
        username, email = username.strip().lower(), email.strip().lower()
        dup = (await db.execute(select(User).where((User.username == username) | (User.email == email)))).first()
        if dup:
            sys.exit("Ya existe un usuario con ese nombre de usuario o correo.")
        temp = generate_temporary_password()
        user = User(username=username, email=email, full_name=full_name.strip(), role_id=role.id,
                    password_hash=hash_password(temp), must_change_password=True, status=UserStatus.active)
        db.add(user)
        await db.flush()
        await audit.record(db, SYSTEM, "users.create", entity_type="user", entity_id=user.id,
                           details={"username": username, "role": ADMIN_ROLE, "via": "cli"})
    print(f"Administrador '{username}' creado.")
    print(f"Contraseña temporal (se muestra una sola vez; deberá cambiarse al entrar): {temp}")


async def verify_audit() -> None:
    async with session_factory()() as db:
        ok, bad = await audit.verify_chain(db)
    print("Cadena de auditoría íntegra." if ok else f"Cadena de auditoría ROTA en la fila {bad}.")
    if not ok:
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(prog="vision")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed")
    ca = sub.add_parser("create-admin")
    ca.add_argument("username")
    ca.add_argument("email")
    ca.add_argument("full_name")
    sub.add_parser("verify-audit")
    sub.add_parser("retention-now")
    mc = sub.add_parser("make-cert")
    mc.add_argument("names", nargs="+")
    mc.add_argument("--out", default="certs")
    args = parser.parse_args()

    if args.cmd == "make-cert":
        from pathlib import Path

        from vision.entrypoints.certs import make_certs

        ca, crt, key = make_certs(Path(args.out), args.names)
        print(f"CA interna:   {ca}  (instálala como autoridad raíz de confianza en los equipos cliente)")
        print(f"Certificado:  {crt}")
        print(f"Clave:        {key}  (no la compartas)")
        return

    async def run() -> None:
        try:
            if args.cmd == "seed":
                await seed()
            elif args.cmd == "create-admin":
                await create_admin(args.username, args.email, args.full_name)
            elif args.cmd == "retention-now":
                from vision.maintenance.retention import run_retention

                run = await run_retention()
                print(f"Depuración {run.status}: {run.counts}, archivos borrados {run.files_deleted}")
            else:
                await verify_audit()
        finally:
            await dispose_engine()

    asyncio.run(run())


if __name__ == "__main__":
    main()
