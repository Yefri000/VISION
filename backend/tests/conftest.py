"""Pruebas contra un PostgreSQL real (base vision_test). El esquema se recrea al iniciar la sesión."""

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_env(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    pairs = (line.split("=", 1) for line in path.read_text(encoding="utf-8").splitlines()
             if "=" in line and not line.lstrip().startswith("#"))
    return {k.strip(): v.strip() for k, v in pairs}


env = load_env(ROOT / ".env")
TEST_URL = os.environ.get("VISION_TEST_DATABASE_URL") or env.get("VISION_TEST_DATABASE_URL")
if not TEST_URL:
    pytest.exit("Define VISION_TEST_DATABASE_URL (ver backend/.env.example)", returncode=2)
os.environ["VISION_DATABASE_URL"] = TEST_URL
os.environ.setdefault("VISION_SECRET_KEY", env.get("VISION_SECRET_KEY", "x" * 48))
os.environ.setdefault("VISION_DATA_KEY", env.get("VISION_DATA_KEY", "A" * 43 + "="))
os.environ["VISION_DATA_DIR"] = str(ROOT / ".test-data")

import httpx  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from vision.core import clock  # noqa: E402
from vision.core.security import hash_password  # noqa: E402
from vision.db.session import dispose_engine, get_engine, session_factory  # noqa: E402
from vision.entrypoints.api import create_app  # noqa: E402
from vision.entrypoints.cli import seed  # noqa: E402
from vision.modules.identity.models import Role, User, UserStatus  # noqa: E402

PASSWORD = "Prueba-Segura-2026"


@pytest.fixture(scope="session", autouse=True)
async def database():
    async with get_engine().begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await dispose_engine()
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, check=True,
                   env={**os.environ, "VISION_DATABASE_URL": TEST_URL}, capture_output=True)
    await seed()
    yield
    await dispose_engine()


@pytest.fixture(autouse=True)
def reset_clock():
    yield
    clock.set_clock(None)


@pytest.fixture(scope="session")
def app():
    return create_app()


class Client(httpx.AsyncClient):
    csrf: str = ""

    async def login(self, identifier: str, password: str = PASSWORD) -> httpx.Response:
        r = await self.post("/api/auth/login", json={"identifier": identifier, "password": password})
        if r.status_code == 200:
            self.csrf = r.json()["csrf_token"]
            self.headers["X-CSRF-Token"] = self.csrf
        return r


@pytest.fixture
async def make_client(app):
    clients: list[Client] = []

    def _make(ip: str = "10.0.0.1") -> Client:
        c = Client(transport=httpx.ASGITransport(app=app, client=(ip, 50000)), base_url="https://testserver")
        clients.append(c)
        return c

    yield _make
    for c in clients:
        await c.aclose()


@pytest.fixture
def unique_ip() -> str:
    n = uuid.uuid4().int
    return f"10.{(n >> 16) % 250 + 1}.{(n >> 8) % 250 + 1}.{n % 250 + 1}"


async def create_user(role: str = "admin", *, must_change: bool = False, active: bool = True,
                      password: str = PASSWORD) -> User:
    tag = uuid.uuid4().hex[:8]
    async with session_factory()() as db, db.begin():
        role_row = (await db.execute(select(Role).where(Role.code == role))).scalar_one()
        user = User(
            username=f"{role}-{tag}", email=f"{role}-{tag}@vision.example.com", full_name=f"Persona {role} {tag}",
            role_id=role_row.id, password_hash=hash_password(password), must_change_password=must_change,
            status=UserStatus.active if active else UserStatus.disabled,
        )
        db.add(user)
    return user
