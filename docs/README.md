# VISION — Diseño inicial (fase 1: análisis)

Sistema web de control de acceso con reconocimiento facial para la Escuela Militar de Ingeniería.

> **Estado: pendiente de revisión y aprobación.** No se ha escrito código de la aplicación. Nada de lo descrito aquí se implementa hasta aprobar este diseño y resolver (o aceptar explícitamente aplazar) las decisiones pendientes de la sección 3.

## Documentos

| # | Documento | Contenido |
|---|---|---|
| 1 | [Arquitectura, carpetas y red](01-arquitectura.md) | Procesos, stack, estructura de carpetas, flujo de reconocimiento, arquitectura de red |
| 2 | [Modelo de datos](02-modelo-datos.md) | Diagrama entidad-relación y diccionario de datos |
| 3 | [Seguridad, roles y autenticación](03-seguridad-roles.md) | Catálogo de permisos, matriz de roles, sesiones, flujo de login, límite de intentos, recuperación |
| 4 | [Identidad visual y login](04-login-identidad.md) | Paleta, tipografía, ojo SVG, máquina de estados, composición, accesibilidad |
| 5 | [Retención de tres meses](05-retencion.md) | Cálculo de vencimientos, proceso diario, respaldos, pruebas |
| 6 | [Plan de implementación y pruebas](06-plan-pruebas.md) | Estrategia de pruebas, fases, entregables |

## 0. Registro de implementación

**Fases 1 a 7 implementadas (1 dic 2026).** 53 pruebas de backend contra PostgreSQL real, 11 de frontend y verificación manual en navegador.

| Fase | Entregado | Verificado |
|---|---|---|
| 1 | Login animado, sesiones, límite de intentos, auditoría, usuarios y roles | Pruebas + navegador |
| 2 | Dashboard con datos reales, personas (documento cifrado), residentes, unidades y grupos | Pruebas + navegador |
| 3 | Servicio de visión: YuNet + SFace, seguimiento, calidad, votación por varios fotogramas, referencias faciales | Pruebas + cámara web real: rostro desconocido y luego identificado en vivo |
| 4 | Puntos de acceso, línea virtual, movimientos automáticos y manuales, antiduplicado, presencia, visitantes y autorizaciones | Pruebas (cruce, acercarse y retirarse, dos rostros, visitas) |
| 5 | Alertas con atención e historial, cámaras (prueba de conexión, editor de línea), monitoreo en vivo y eventos en tiempo real | Pruebas + navegador |
| 6 | Reportes PDF/Excel/CSV, visor y verificación de auditoría, retención diaria de 3 meses con cola de archivos y huérfanos, configuración | Pruebas (vencimiento por calendario, borrado de archivos) + navegador |
| 7 | Modo producción con HTTPS, Docker Compose, Caddy con CSP, respaldo y restauración, firewall, servicios de Windows, documentación | HTTPS por IP de red local en este equipo |

**Pendiente de verificar fuera de este entorno:** acceso desde otra computadora física de la red EMI, cruce de línea con personas caminando frente a una cámara instalada, despliegue con Docker en un servidor Linux (no hay Docker en este equipo), carga con el número real de cámaras.

Decisiones tomadas al implementar (revisables):

| Tema | Decisión | Motivo |
|---|---|---|
| D-15 / D-16 | Instrument Sans y **un solo ojo** | Propuesta aprobada sin cambios |
| D-04 | Recuperación solo por administrador | No hay SMTP confirmado; no se simula el correo |
| D-14 | Desafío de prueba de trabajo de 16 bits tras 10 fallos a una cuenta desde varias IP | Frena ataques sin bloquear a la víctima |
| D-12 / D-13 / umbrales | Valores configurables desde la interfaz | Pendientes de calibración y aprobación |
| Galería facial | Comparación en memoria (NumPy) en lugar de pgvector | pgvector no está disponible para PostgreSQL en Windows sin compilar; con cientos o pocos miles de personas la comparación en memoria es instantánea |
| Video en vivo | MJPEG anotado servido por la API en lugar de WebRTC/MediaMTX | Un componente menos; suficiente en red local. MediaMTX queda como mejora si se necesitan muchas cámaras simultáneas |
| Redis | No se usa; eventos por `LISTEN/NOTIFY` de PostgreSQL | Menos piezas que operar |
| Foto de referencia | También desde una cámara de VISION (p. ej. en la puerta), además de la cámara del equipo o un archivo | Registro práctico en el punto de acceso |
| Coincidencia incierta al cruzar | Se registra el movimiento "sin evaluar" con revisión pendiente y alerta; al confirmar se evalúa la autorización | La identificación no es autorización; un humano decide |
| Desconocido | Alerta solo cuando intenta **ingresar** (cruza la línea hacia adentro); si solo pasa frente a la cámara queda como evento | Evita saturar de alertas |
| Antiduplicado | Un intento denegado no bloquea un ingreso autorizado posterior | Caso real: visitante sin autorización que la obtiene minutos después |
| Votos de identidad | Ventana móvil de 8 muestras | La identidad se actualiza si la persona sigue en cuadro o cambia la galería |
| Entorno de desarrollo | PostgreSQL 17 nativo, Python 3.11 | Docker no instalado; las imágenes de producción usan Python 3.12 |

## 1. Situación inicial del proyecto

- `D:\VISION` está vacío salvo las skills en `.claude/skills` y `skills-lock.json`. No es repositorio git. No hay código previo (no se reutiliza SIRAF).
- Equipo de desarrollo: Windows 11, Node 24, Python 3.15, git. **No** hay PostgreSQL ni Docker instalados.
- Skills útiles para este proyecto: `frontend-design`, `animate`, `choreograph`, `apple-design`, `emil-design-eng`, `animation-performance`, `review-animations`, `ask-sonner`, `pick-ui-library`, `break-ui`, `mobile-native`, `find-animation-opportunities`. Las de Swift/Expo no aplican.

## 2. Decisiones técnicas principales

| # | Decisión | Alternativa descartada y motivo |
|---|---|---|
| T-01 | Aplicación web centralizada en un servidor, acceso por navegador | Instalación por equipo: contradice el requisito |
| T-02 | Procesos separados: api, vision-worker, maintenance, mediamtx, postgres, proxy | Monolito: un fallo del modelo tumbaría el login y los registros |
| T-03 | Video por WebRTC desde MediaMTX; detecciones por WebSocket dibujadas en canvas | Enviar fotogramas por la API: no escala y duplica carga |
| T-04 | PostgreSQL + pgvector para embeddings | Base vectorial aparte: un componente más sin necesidad a esta escala |
| T-05 | Sesiones opacas en servidor con cookie `__Host-` HttpOnly + CSRF | JWT en localStorage: expuesto a XSS y difícil de revocar |
| T-06 | Argon2id con hash ficticio para usuarios inexistentes | — |
| T-07 | Throttling en tres ámbitos (cuenta+IP, IP, cuenta) persistido en PostgreSQL | Solo por cuenta: permite bloquear a terceros; solo en JS: evadible |
| T-08 | Movimiento = track que cruza una línea virtual + antiduplicado | Movimiento por detección: genera entradas falsas |
| T-09 | Identificación y autorización como resultados separados | — |
| T-10 | `expires_at` por fila calculado por trigger en BD + proceso diario con cola de borrado de archivos | Borrado mensual en bloque: contradice el requisito |
| T-11 | Auditoría append-only con cadena de hashes y verificación diaria | Tabla editable: sin integridad |
| T-12 | Detector YuNet + reconocedor SFace (licencias permisivas) detrás de un adaptador | InsightFace como base: mejor precisión pero sus modelos preentrenados son de uso no comercial (R-03) |
| T-13 | Sin Redis en la versión inicial (LISTEN/NOTIFY) | Se añadirá si las pruebas de carga lo requieren |
| T-14 | Docker Compose sobre Ubuntu Server 24.04 LTS | Instalación manual: no reproducible |

## 3. Decisiones pendientes (no se inventan; requieren respuesta)

| # | Pendiente | Quién decide | Bloquea |
|---|---|---|---|
| D-01 | Hardware del servidor (CPU, RAM, **GPU sí/no**, disco) y sistema operativo; cuántas cámaras simultáneas | TI EMI | Fase 3 (capacidad de cámaras), fase 7 |
| D-02 | IP fija, nombre DNS interno (evitar `.local`), certificado de la CA institucional, NTP | TI EMI | Fase 7 |
| D-03 | Modelo facial definitivo según licencia y precisión medida | Institución + equipo | Fase 3 |
| D-04 | ¿Existe servidor de correo saliente (SMTP) para recuperación por correo? | TI EMI | Recuperación autoservicio |
| D-05 | Base legal, consentimiento y aviso para datos biométricos; responsable del tratamiento | Asesoría legal EMI | Registro de rostros reales |
| D-06 | Aprobación de la matriz de roles y permisos | Dirección / seguridad | Fase 1 (se implementa la propuesta, editable) |
| D-07 | Categorías definitivas de personas (residente, personal, visitante, ¿otras?) | Institución | Fase 2 |
| D-08 | Qué "información autorizada" adicional se guarda en la ficha | Institución + legal | Fase 2 |
| D-09 | Retención de autorizaciones de visita | Institución | Fase 6 |
| D-10 | Retención de la auditoría de seguridad | Institución | Fase 6 |
| D-11 | Tratamiento de presencias prolongadas (>3 meses sin salida) | Institución | Fase 4 |
| D-12 | Duración de sesión (propuesta 30 min inactividad / 12 h absoluta) | Seguridad | Fase 1 (valor por defecto configurable) |
| D-13 | Umbrales de throttling por IP y por cuenta | Seguridad | Fase 1 (valor por defecto configurable) |
| D-14 | Desafío anti-automatización autoalojado (prueba de trabajo) | Equipo | Fase 1 |
| D-15 | Tipografía (propuesta Instrument Sans) y validación de la paleta | Usuario | Fase 1 |
| D-16 | Un ojo o dos ojos en el símbolo | Usuario | Fase 1 |
| D-17 | Responsabilidad sobre reportes exportados fuera del sistema | Institución | Fase 6 |
| D-18 | Retención de respaldos (propuesta 7 días) y ubicación | TI EMI | Fase 7 |
| D-19 | ¿Se permite retención legal excepcional de evidencias en investigaciones? | Legal | Fase 6 |
| D-20 | Origen de fotos y videos de prueba con autorización documentada | Usuario | Fase 3 |

## 4. Riesgos

| # | Riesgo | Impacto | Mitigación |
|---|---|---|---|
| R-01 | Python 3.15 del equipo es demasiado nuevo para ONNX Runtime/OpenCV | Alto | `uv` fija Python 3.12 para el backend; producción en contenedores |
| R-02 | Sin Docker ni PostgreSQL en el equipo de desarrollo | Medio | Fase 0: instalar Docker Desktop + WSL2 |
| R-03 | Licencias de modelos faciales (InsightFace preentrenado = no comercial) | Alto | Base con modelos de licencia permisiva; adaptador para cambiar |
| R-04 | Precisión con iluminación, ángulo, gorras o uniformes iguales | Alto | Puntos de captura controlados, votación por track, cola de dudosas, calibración con datos reales autorizados |
| R-05 | Suplantación con foto o pantalla (sin detección de vida) | Alto | Fuera del alcance inicial; identificación ≠ autorización; evaluar anti-spoofing o cámaras con profundidad |
| R-06 | Capacidad sin GPU: pocas cámaras a pocos FPS | Medio-alto | Medir en fase 3; FPS de procesamiento configurable; GPU si D-01 lo permite |
| R-07 | Wi-Fi con aislamiento de clientes o VLANs que impidan llegar al servidor | Medio | Verificación con TI antes de la fase 7 |
| R-08 | `.local` causa fallos de resolución por mDNS | Medio | Usar dominio interno real o `.internal` |
| R-09 | Certificado no confiable genera advertencias en cada PC | Medio | CA institucional o distribución de la CA por GPO |
| R-10 | Datos biométricos sin marco de consentimiento aprobado | Alto (legal/reputacional) | Solo datos de prueba hasta resolver D-05 |
| R-11 | Bloqueo masivo de PCs tras un NAT compartido por el contador por IP | Bajo-medio | Bloqueo por IP progresivo y corto; umbrales configurables |
| R-12 | Respaldos que conservan datos vencidos más allá de 3 meses | Medio | Retención de respaldos acotada y documentada (D-18) |
| R-13 | Desincronización de reloj entre cámaras y servidor | Medio | NTP; la hora oficial del movimiento es la del servidor |
| R-14 | Alcance amplio (13 módulos) | Alto | Fases con entregables probados; no avanzar sin cerrar la anterior |
