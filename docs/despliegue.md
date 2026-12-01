# Despliegue de VISION en la red de la EMI

VISION se instala **una sola vez** en un servidor. Las demás computadoras solo usan el navegador.

```
PC de usuario ──HTTPS 443──▶ Servidor VISION ──RTSP──▶ cámaras IP
                              ├─ web (Caddy: HTTPS + interfaz)
                              ├─ api (FastAPI)
                              ├─ worker (reconocimiento facial)
                              ├─ maintenance (retención, salud de cámaras)
                              └─ db (PostgreSQL, sin puertos publicados)
```

Antes de empezar, TI debe resolver: IP fija del servidor, nombre DNS interno, certificado y NTP (decisiones D-01, D-02 en [README.md](README.md)). Evita el sufijo `.local` (mDNS); usa un subdominio interno de la EMI o `.internal`.

## Opción A (recomendada): servidor Linux con Docker

1. Instalar Ubuntu Server 24.04 LTS, Docker Engine y el plugin Compose. Configurar NTP.
2. Copiar el proyecto a `/opt/vision`.
3. Copiar los modelos de visión a `/opt/vision/backend/models/` (no están en git):
   - `face_detection_yunet_2023mar.onnx` (SHA-256 `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`)
   - `face_recognition_sface_2021dec.onnx` (SHA-256 `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79`)
   Origen: repositorio oficial OpenCV Zoo (licencias MIT y Apache 2.0).
4. Configurar secretos:
   ```bash
   cd /opt/vision/infra/compose && cp .env.example .env
   python3 -c "import secrets,base64;print('VISION_SECRET_KEY='+secrets.token_urlsafe(48));print('VISION_DATA_KEY='+base64.urlsafe_b64encode(secrets.token_bytes(32)).decode());print('POSTGRES_PASSWORD='+secrets.token_urlsafe(24))"
   ```
   Pega los valores en `.env` y define `VISION_HOST`. **Guarda `VISION_DATA_KEY` fuera del servidor**: sin ella no se pueden leer los documentos cifrados de un respaldo.
5. Levantar: `docker compose up -d --build`. El servicio `migrate` crea las tablas y el catálogo de roles.
6. Crear el primer administrador (muestra una contraseña temporal una sola vez):
   ```bash
   docker compose run --rm api vision create-admin admin admin@emi.edu.bo "Nombre Apellido"
   ```
7. Certificado:
   - Con certificado de la CA de la EMI: colócalo en `infra/compose/certs/`, descomenta el volumen y la línea `tls /certs/...` del Caddyfile.
   - Sin él: Caddy usa `tls internal`. Exporta su CA raíz (`docker compose cp web:/data/caddy/pki/authorities/local/root.crt .`) y distribúyela por GPO como "Entidad de certificación raíz de confianza".
8. Firewall: `sudo USERS_NET=<red de usuarios> ADMIN_NET=<red de administración> bash infra/scripts/firewall-ubuntu.sh`.
9. Respaldos: programar `infra/backup/backup.sh` en cron (02:15). Probar `restore.sh` en un equipo de pruebas.

## Opción B: servidor Windows sin Docker

1. Instalar PostgreSQL 17 (solo escucha en `localhost`), Python 3.12 y Node 24.
2. Backend: crear `backend\.venv`, `pip install -e .`, completar `backend\.env` (ver `.env.example`), `alembic upgrade head`, `vision seed`, `vision create-admin …`.
3. Frontend: `cd apps\web && npm ci && npx vite build`.
4. Certificado: con la CA de la EMI, o generar uno interno:
   ```powershell
   backend\.venv\Scripts\vision.exe make-cert vision.emi.internal 192.168.1.100 --out certs
   ```
   Distribuye `certs\vision-ca.crt` a los equipos cliente (GPO o instalación manual como raíz de confianza).
5. En `backend\.env`: `VISION_WEB_DIST=<ruta>\apps\web\dist` y `VISION_ALLOWED_ORIGINS=["https://vision.emi.internal"]`.
6. Registrar los tres procesos para que arranquen con Windows: `infra\scripts\windows-services.ps1` (como administrador).
7. Firewall: `infra\scripts\windows-firewall.ps1 -UsersNet 192.168.1.0/24`.

Las cámaras USB funcionan mejor si el servicio de visión corre en la sesión del usuario que inició Windows; para producción se recomiendan cámaras IP (RTSP).

## Verificación desde otra computadora

1. En la PC cliente: `nslookup vision.emi.internal` debe devolver la IP del servidor.
2. `Test-NetConnection vision.emi.internal -Port 443` debe indicar `TcpTestSucceeded : True`. Si falla solo por Wi-Fi, revisar el aislamiento de clientes del SSID.
3. Abrir `https://vision.emi.internal` en Chrome, Edge o Firefox: no debe aparecer advertencia de certificado.
4. Iniciar sesión, abrir Monitoreo y confirmar que la imagen de las cámaras llega en vivo.

## Probado en el entorno de desarrollo

- Servidor en modo producción (HTTPS con CA interna, interfaz servida por la API, cookie `__Host-` segura) accedido por la IP de red local del equipo: inicio de sesión, sesión y rutas del cliente correctos.
- **Pendiente**: prueba desde otra computadora física de la red EMI, con el nombre DNS y el firewall definitivos.
