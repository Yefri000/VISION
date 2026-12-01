# VISION

Sistema web de control de acceso con reconocimiento facial para la Escuela Militar de Ingeniería.
El diseño completo está en [docs/](docs/README.md).

## Estado

Fase 1 implementada: inicio de sesión animado, autenticación contra PostgreSQL, límite de intentos validado en
el servidor, sesiones con cookie HttpOnly + CSRF, auditoría encadenada e inmutable, y administración de usuarios,
roles y excepciones de permisos.

## Desarrollo local (Windows)

Requisitos: PostgreSQL 17, Python 3.11+ y Node 24.

1. Backend

   ```powershell
   cd backend
   python -m venv .venv
   .venv\Scripts\python -m pip install -e ".[dev]"
   copy .env.example .env   # completar contraseñas y VISION_SECRET_KEY
   .venv\Scripts\alembic upgrade head
   .venv\Scripts\vision seed
   .venv\Scripts\vision create-admin USUARIO CORREO "NOMBRE COMPLETO"
   .venv\Scripts\uvicorn vision.entrypoints.api:app --app-dir src --env-file .env --port 8000
   ```

   `create-admin` muestra una contraseña temporal una sola vez; al entrar se pide cambiarla.

2. Frontend

   ```powershell
   cd apps\web
   npm install
   npm run dev
   ```

   Abrir http://localhost:5173. Vite reenvía `/api` al backend, así navegador y API comparten origen.

## Pruebas

```powershell
cd backend; .venv\Scripts\python -m pytest
```

```powershell
cd apps\web; npm test; npm run typecheck
```

Las pruebas del backend usan una base PostgreSQL real separada (`VISION_TEST_DATABASE_URL`) que se recrea en cada
ejecución.

## Comandos del servidor

| Comando | Uso |
|---|---|
| `vision seed` | Sincroniza el catálogo de permisos y la matriz de roles |
| `vision create-admin` | Crea un administrador con contraseña temporal |
| `vision verify-audit` | Verifica la integridad de la cadena de auditoría |
