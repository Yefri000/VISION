# 1. Arquitectura técnica, estructura de carpetas y red

> Estado: **propuesta para revisión**. Ninguna versión de librería se instala hasta aprobar este documento y validar versiones en la fase 1.

## 1.1 Vista general

VISION es una aplicación web centralizada. Todo el procesamiento ocurre en **un servidor central**; los clientes son navegadores.

```
                     Red institucional EMI (LAN / Wi-Fi)
 ┌──────────────┐  ┌──────────────┐  ┌──────────────┐
 │ PC operador  │  │ PC gestión   │  │ PC auditor   │      Navegador (Chrome/Edge/Firefox)
 └──────┬───────┘  └──────┬───────┘  └──────┬───────┘
        └────────── HTTPS 443 (único puerto expuesto) ─────────┐
                                                               ▼
┌─────────────────────────── SERVIDOR VISION ───────────────────────────────────┐
│  ┌─────────────────────────────┐                                              │
│  │ Proxy inverso (Caddy)       │  TLS, cabeceras de seguridad, sirve el SPA,  │
│  │                             │  enruta /api, /ws y /video                   │
│  └──┬─────────────┬────────┬───┘                                              │
│     │ /api /ws    │ /video │ estático (React compilado)                       │
│     ▼             ▼                                                           │
│  ┌──────────┐  ┌───────────────┐   ┌──────────────────────┐                   │
│  │ API      │  │ MediaMTX      │◀──│ Cámaras IP (RTSP) /  │ VLAN de cámaras   │
│  │ FastAPI  │  │ RTSP→WebRTC   │   │ cámaras virtuales    │                   │
│  └──┬───┬───┘  └──────┬────────┘   └──────────────────────┘                   │
│     │   │             │ RTSP interno                                          │
│     │   │      ┌──────▼───────────────────────┐                               │
│     │   │      │ Worker de visión (Python)    │ detección, seguimiento,       │
│     │   │      │ OpenCV + ONNX Runtime        │ comparación, cruce de línea   │
│     │   │      └──────┬───────────────────────┘                               │
│     │   │             │ eventos consolidados                                  │
│     │   ▼             ▼                                                       │
│     │ ┌──────────────────────────────┐   ┌──────────────────────────────┐     │
│     │ │ PostgreSQL 17 + pgvector     │   │ Almacenamiento privado       │     │
│     │ │ (solo red interna Docker)    │   │ /srv/vision/data (evidencias,│     │
│     │ └──────────────────────────────┘   │ fotos, exportaciones)        │     │
│     │                                    └──────────────────────────────┘     │
│     ▼                                                                         │
│  ┌──────────────────────────────┐                                             │
│  │ Worker de mantenimiento      │ retención diaria, salud de cámaras,         │
│  │ (scheduler)                  │ limpieza de archivos, copias de seguridad   │
│  └──────────────────────────────┘                                             │
└───────────────────────────────────────────────────────────────────────────────┘
```

### Procesos

| Proceso | Responsabilidad | Escala |
|---|---|---|
| **proxy** (Caddy) | TLS, HSTS, CSP, compresión, sirve el frontend compilado, reenvía `/api`, `/ws`, `/video`. | 1 |
| **api** (FastAPI + Uvicorn) | REST, WebSocket de eventos en vivo, autenticación, autorización, auditoría, exportaciones. | N workers |
| **vision-worker** | Lee streams, detecta, sigue, reconoce, decide cruce de línea y produce eventos. Nunca habla con el navegador. | 1 por grupo de cámaras |
| **maintenance** | Tareas programadas: retención, cola de borrado de archivos, verificación de cámaras, verificación de cadena de auditoría, respaldos. | 1 (con lock de PostgreSQL) |
| **mediamtx** | Reempaqueta RTSP de cámaras a WebRTC/HLS para el navegador. El video **no** pasa por la API. | 1 |
| **postgres** | Única fuente de verdad. No expuesto fuera del servidor. | 1 (+ réplica opcional) |

### Por qué esta separación

- **El video y la API van por caminos distintos.** El navegador recibe video por WebRTC desde MediaMTX y las cajas de detección por WebSocket desde la API; el frontend las dibuja sobre un `<canvas>`. Así la API no transporta fotogramas y el monitoreo escala.
- **El worker de visión está aislado.** Si un modelo falla o consume toda la CPU/GPU, el login, los registros y la auditoría siguen funcionando.
- **Sin broker adicional en la versión inicial.** La comunicación worker → API usa `LISTEN/NOTIFY` de PostgreSQL más la tabla de eventos. Redis se añade solo si las pruebas de carga lo justifican (decisión registrada en riesgos).

## 1.2 Stack propuesto

| Capa | Elección | Motivo |
|---|---|---|
| Frontend | React 19, TypeScript estricto, Vite | Requisito; Vite compila un SPA estático que sirve el proxy. |
| Estilos | Tailwind CSS v4 + tokens CSS propios, `cva` + `clsx` | Variantes tipadas por componente, temas claro/oscuro por variables. |
| Primitivas UI | Base UI | Diálogos, menús, selects y popovers accesibles sin estilos impuestos. |
| Animación | `motion` (solo login, transiciones con salida, resortes); CSS para hover/focus | Ligera; resortes para el ojo. |
| Iconos | `lucide-react` | Requisito. |
| Datos servidor | TanStack Query | Caché, reintentos, invalidación tras mutaciones. |
| Rutas | TanStack Router (o React Router 7) | Rutas tipadas y guardas por permiso. *Decisión menor pendiente.* |
| Formularios | react-hook-form + zod | Validación en cliente con el mismo esquema de mensajes que el servidor. |
| Estado UI | zustand | Tema, preferencias, estado del monitoreo. |
| Notificaciones | Sonner | Toasts discretos. |
| Gráficos | Recharts (estáticos), Liveline (series en vivo del monitoreo) | |
| Tablas | TanStack Table + paginación en servidor | |
| Backend | Python **3.12** , FastAPI, Pydantic v2 | Ver riesgo R-01: Python 3.15 instalado es demasiado nuevo para ONNX Runtime/OpenCV. |
| ORM / migraciones | SQLAlchemy 2 (async, asyncpg) + Alembic | |
| Hash de contraseñas | `argon2-cffi` (Argon2id) | Requisito. |
| BD | PostgreSQL 17 + `pgvector` + `pgcrypto` | Vectores faciales con índice HNSW; cifrado de columnas sensibles. |
| Visión | OpenCV, ONNX Runtime; detector **YuNet**, reconocedor **SFace** (OpenCV Zoo) como base; adaptador para modelos alternativos | Licencias permisivas. Ver R-03. |
| Seguimiento | Rastreador tipo ByteTrack/SORT (IoU + Kalman) | Seguimiento entre fotogramas y cruce de línea. |
| Streaming | MediaMTX | RTSP → WebRTC con baja latencia. |
| Reportes | WeasyPrint (PDF), openpyxl (Excel), `csv` (CSV) | Generados en servidor, nunca en el navegador. |
| Despliegue | Docker Compose sobre Ubuntu Server 24.04 LTS | Reproducible; un comando para levantar. |
| Gestor Python | `uv` | Fija versión de Python por proyecto, independiente del Python del sistema. |

## 1.3 Estructura de carpetas

```
VISION/
├── apps/
│   └── web/                          # Frontend React
│       ├── public/
│       ├── src/
│       │   ├── app/                  # arranque, router, providers, guardas de permisos
│       │   ├── brand/                # ojo SVG, wordmark, tokens de marca
│       │   │   └── eye/              # VisionEye.tsx, máquina de estados, hooks de seguimiento
│       │   ├── components/           # UI reutilizable (Button, Field, DataTable, EmptyState…)
│       │   ├── features/             # un directorio por módulo, cada uno con api/, components/, routes/
│       │   │   ├── auth/             # login, recuperación, cambio de contraseña
│       │   │   ├── dashboard/
│       │   │   ├── monitoring/
│       │   │   ├── recognition/
│       │   │   ├── persons/
│       │   │   ├── residents/
│       │   │   ├── movements/
│       │   │   ├── alerts/
│       │   │   ├── cameras/
│       │   │   ├── visitors/
│       │   │   ├── reports/
│       │   │   ├── users/
│       │   │   ├── audit/
│       │   │   └── settings/
│       │   ├── lib/                  # cliente HTTP (CSRF, errores), ws, formato de fechas
│       │   ├── styles/               # tokens.css, temas
│       │   └── types/                # tipos generados desde OpenAPI
│       └── tests/                    # Vitest + Playwright
│
├── backend/
│   ├── pyproject.toml                # un paquete, varios entrypoints
│   ├── alembic/                      # migraciones
│   ├── src/vision/
│   │   ├── core/                     # config, seguridad, logging, errores, reloj
│   │   ├── db/                       # sesión, base de modelos, tipos
│   │   ├── auth/                     # sesiones, throttling, recuperación, CSRF
│   │   ├── authz/                    # permisos, dependencias require(...)
│   │   ├── audit/                    # registro encadenado por hash
│   │   ├── modules/                  # un subpaquete por dominio: models, schemas, service, router
│   │   │   ├── users/  persons/  residents/  visitors/
│   │   │   ├── cameras/  access_points/  movements/  alerts/
│   │   │   ├── recognition/  reports/  dashboard/  settings/
│   │   ├── storage/                  # almacenamiento privado de archivos
│   │   ├── realtime/                 # WebSocket + LISTEN/NOTIFY
│   │   ├── vision_engine/            # worker: captura, detector, reconocedor, tracker, línea
│   │   │   └── models/               # adaptadores de modelos (YuNet, SFace, …)
│   │   ├── maintenance/              # retención, salud de cámaras, verificación de auditoría
│   │   └── entrypoints/              # api.py, vision_worker.py, maintenance.py, cli.py
│   └── tests/                        # pytest: unit, integración (PostgreSQL real), e2e
│
├── infra/
│   ├── compose/                      # docker-compose.yml, .env.example
│   ├── caddy/                        # Caddyfile
│   ├── mediamtx/                     # mediamtx.yml
│   ├── postgres/                     # init, extensiones, parámetros
│   ├── backup/                       # scripts de respaldo y restauración
│   └── scripts/                      # instalación en servidor, firewall, certificados
│
├── test-assets/                      # SOLO material sintético o autorizado (ver README propio)
│   ├── faces/                        # rostros de prueba con constancia de autorización
│   └── videos/                       # videos para cámaras virtuales
│
├── docs/                             # este diseño, ADRs, manuales de despliegue y operación
└── .claude/                          # skills del proyecto
```

Reglas:
- Un módulo de backend nunca importa el `service` de otro módulo salvo por su interfaz pública; las reglas de negocio no viven en routers.
- El frontend obtiene tipos del esquema OpenAPI generado por FastAPI; no se escriben a mano.
- Ningún secreto en el repositorio: `.env` local, `.env.example` versionado.

## 1.4 Flujo de reconocimiento (resumen)

```
fotograma → detector (YuNet) → rostros + landmarks
          → tracker (asigna track_id estable entre fotogramas)
          → por track: evaluación de calidad (tamaño, nitidez, pose, iluminación)
          → si calidad suficiente: alinear → embedding (SFace) → búsqueda pgvector (top-k)
          → votación acumulada por track (varios fotogramas, no uno)
          → clasificación: identificada | incierta | desconocida | (estado persona: inactiva/suspendida)
          → cruce de la línea virtual configurada → dirección (entrada/salida)
          → regla de autorización (persona activa, visitante con autorización vigente, punto permitido)
          → movimiento + evento + alerta (si corresponde) + evidencia
```

- La identificación y la autorización son pasos distintos y se guardan en columnas distintas.
- Solo un **cruce de línea completo** de un track genera movimiento. Acercarse y retirarse no cruza la línea.
- Se aplica además un intervalo antiduplicado configurable por persona y punto de acceso.
- Los umbrales (similitud, calidad, nº de fotogramas para votar) son configurables y se calibran con datos de prueba en la fase 3; no se fijan valores a ciegas.

## 1.5 Arquitectura de red para acceso desde otras computadoras

### Topología recomendada

```
  Internet ──X── (sin publicación)                       
                                                         
  ┌──────────── Red EMI ─────────────────────────────┐   
  │                                                  │   
  │  VLAN usuarios (LAN + Wi-Fi institucional)       │   
  │    PCs ─────── HTTPS 443 ─────┐                  │   
  │                               ▼                  │   
  │                     ┌──────────────────┐         │   
  │  DNS interno ──────▶│ Servidor VISION  │         │   
  │  vision.<dominio>   │ IP fija          │         │   
  │                     └────────┬─────────┘         │   
  │  VLAN cámaras                │ RTSP 554 (solo    │   
  │    Cámaras IP ◀──────────────┘  servidor→cámara) │   
  └──────────────────────────────────────────────────┘   
```

### Requisitos

| Elemento | Propuesta | Pendiente de TI EMI |
|---|---|---|
| IP del servidor | Reserva DHCP o IP estática | Sí: dirección real |
| Nombre | Registro A en DNS interno | Sí: ver nota sobre `.local` |
| Certificado | Emitido por la CA interna de la EMI; alternativa: CA propia de VISION (Caddy `tls internal`) distribuida a los equipos por GPO | Sí |
| Firewall servidor | Entrante: 443 (y 80 solo para redirigir) desde VLAN usuarios; 22 solo desde red de administración. Saliente: 554 hacia VLAN cámaras. Todo lo demás denegado. | Validar |
| PostgreSQL | Solo en red interna de Docker; puerto 5432 **no** publicado | — |
| Wi-Fi | Verificar que no tenga *client isolation* entre SSID de usuarios y la red del servidor | Sí |
| Acceso desde Internet | No se contempla. Si se requiere, VPN institucional, nunca puerto abierto | Decisión institucional |
| Hora | NTP en servidor y cámaras (los movimientos dependen de la hora) | Sí: servidor NTP |

**Nota sobre `vision.emi.local`:** el sufijo `.local` está reservado para mDNS (RFC 6762) y causa resoluciones intermitentes en Windows, macOS y móviles. Se recomienda un subdominio del dominio real de la EMI resuelto solo internamente (DNS dividido) o el sufijo `.internal`, reservado para redes privadas. La decisión es de TI.

Durante el desarrollo: `https://<IP-del-equipo-de-desarrollo>` con certificado de la CA de desarrollo, documentado en `docs/despliegue.md` (fase 7).
