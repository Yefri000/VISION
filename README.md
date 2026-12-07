# VISION

Sistema web de control de acceso con reconocimiento facial para la Escuela Militar de Ingeniería.
El diseño completo está en [docs/](docs/README.md).

## Estado

Fases 1 a 7 implementadas: login animado, autenticación y roles, personas y residentes, reconocimiento facial
automático con seguimiento y línea virtual, movimientos, visitantes, alertas en tiempo real, cámaras y monitoreo,
reportes, auditoría, retención de tres meses y despliegue. Detalle y pendientes en [docs/README.md](docs/README.md).

Documentación: [despliegue](docs/despliegue.md), [operación](docs/operacion.md), [manual de uso](docs/manual-usuario.md).

## Usar VISION en esta PC

- **Iniciar:** doble clic en `Iniciar VISION.cmd`. Arranca todo en segundo plano y abre http://localhost:8000.
- **Detener:** doble clic en `Detener VISION.cmd` (libera también la cámara web).
- Registros de cada proceso: `backend\logs\`.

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

   En otras dos terminales, el servicio de visión y el de mantenimiento (necesitan los modelos en `backend\models`,
   ver [docs/despliegue.md](docs/despliegue.md)):

   ```powershell
   backend\.venv\Scriptsision-worker.exe
   ```

   ```powershell
   backend\.venv\Scriptsision-maintenance.exe
   ```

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
| `vision retention-now` | Ejecuta la depuración de 3 meses (p. ej. tras restaurar un respaldo) |
| `vision make-cert NOMBRE…` | Crea una CA interna y un certificado HTTPS para la red local |
