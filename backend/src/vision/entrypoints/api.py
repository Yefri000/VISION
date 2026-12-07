from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

import vision.db.models  # noqa: F401  (registra todas las tablas)
from vision.auth.router import router as auth_router
from vision.core.config import get_settings
from vision.db.session import dispose_engine, get_db
from vision.modules.access.router import router as access_router
from vision.modules.identity.users_router import router as users_router
from vision.modules.operations.router import router as operations_router
from vision.modules.persons.router import router as persons_router
from vision.modules.reports.router import router as reports_router
from vision.realtime.hub import hub
from vision.realtime.hub import router as realtime_router

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cache-Control": "no-store",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await hub.stop()
    await dispose_engine()


def create_app() -> FastAPI:
    app = FastAPI(title="VISION API", version="0.1.0", lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            if k == "Cache-Control" and "cache-control" in response.headers:
                continue
            response.headers.setdefault(k, v)
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        errors = []
        for e in exc.errors():
            field = ".".join(str(p) for p in e["loc"][1:]) or None
            message = str(e.get("ctx", {}).get("error", e["msg"])).removeprefix("Value error, ")
            if field and field.endswith("email"):
                message = "Escribe un correo electrónico válido."
            elif e["type"] == "string_too_short":
                message = f"Debe tener al menos {e['ctx']['min_length']} caracteres."
            elif e["type"] == "string_too_long":
                message = f"Debe tener como máximo {e['ctx']['max_length']} caracteres."
            elif e["type"] == "missing":
                message = "Este campo es obligatorio."
            errors.append({"field": field, "message": message})
        return JSONResponse({"detail": "Revisa los datos enviados.", "errors": errors}, status_code=422)

    @app.get("/api/health")
    async def health(db: AsyncSession = Depends(get_db)) -> dict:
        await db.execute(text("SELECT 1"))
        return {"status": "ok"}

    app.include_router(auth_router)
    app.include_router(users_router)
    for r in (persons_router, access_router, operations_router, reports_router, realtime_router):
        app.include_router(r)
    mount_frontend(app)
    return app


def mount_frontend(app: FastAPI) -> None:
    """Sirve el SPA compilado (VISION_WEB_DIST) con respaldo a index.html para las rutas del cliente."""
    dist = get_settings().web_dist
    if not dist:
        return
    root = Path(dist).resolve()
    index = root / "index.html"
    if not index.exists():
        raise RuntimeError(f"VISION_WEB_DIST no contiene index.html: {root}")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "No encontrado."}, status_code=404)
        target = (root / path).resolve()
        if path and root in target.parents and target.is_file():
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(target, headers={"Cache-Control": cache})
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


app = create_app()
