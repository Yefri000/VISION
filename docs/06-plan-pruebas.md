# 6. Plan de implementación y pruebas

> Estado: **propuesta para revisión**. Cada fase termina con sus pruebas en verde y una demostración funcional; una funcionalidad no se declara terminada sin haberse probado.

## 6.1 Estrategia de pruebas

| Nivel | Herramienta | Qué cubre |
|---|---|---|
| Unitarias backend | pytest | Reglas de negocio, throttling, cálculo de vencimientos, tracker y cruce de línea con trayectorias sintéticas |
| Integración backend | pytest + PostgreSQL real en contenedor (Testcontainers) | Repositorios, migraciones, triggers, permisos por endpoint, auditoría encadenada |
| Unitarias frontend | Vitest + Testing Library | Componentes, máquina de estados del ojo, formularios |
| Extremo a extremo | Playwright (Chromium, Firefox, WebKit) | Flujos completos contra el stack real en Docker |
| Visión | Conjunto de videos de prueba autorizados + métricas | Tasa de identificación, falsos positivos, desconocidos, duplicados por cruce |
| Carga | Locust | Login concurrente, listados paginados, WebSocket de eventos |
| Seguridad | Pruebas dirigidas + OWASP ZAP (pasivo) sobre el entorno de pruebas | Autenticación, CSRF, autorización horizontal y vertical, cabeceras |
| Accesibilidad | axe-core en Playwright | Login y pantallas principales, ambos temas |

Matriz de autorización automatizada: una prueba parametrizada recorre **cada endpoint × cada rol** y verifica 200/403 según la matriz del documento 03. Si se añade un endpoint sin permiso declarado, la prueba falla.

## 6.2 Fases

### Fase 0 — Preparación del entorno (antes de la fase 1)
- Inicializar repositorio git y estructura de carpetas.
- Instalar Docker (Docker Desktop con WSL2 en el equipo de desarrollo) y `uv`; fijar Python 3.12 para el backend.
- Validar versiones exactas de cada dependencia y registrarlas (lockfiles).
- Compose de desarrollo: postgres + pgvector, api, web (Vite), mailpit (correo de prueba local).

### Fase 1 — Base, login, autenticación, usuarios y roles
Entregables: migraciones iniciales, catálogo de permisos, seed del primer administrador mediante comando CLI (contraseña generada y mostrada una vez), login animado completo, sesiones, CSRF, throttling, recuperación (vía administrador; vía correo si D-04 se aprueba), módulo de usuarios, auditoría encadenada, layout con barra lateral filtrada por permisos, temas claro/oscuro.
Pruebas: login correcto · incorrecto · tres fallos · bloqueo de 30 s validado en servidor (petición directa con `curl` durante el bloqueo → 429) · reactivación tras 30 s · éxito reinicia contador · usuario desactivado no entra y recibe el mismo mensaje · mensajes idénticos para usuario inexistente · último administrador protegido · revocación de sesiones al desactivar y al cambiar contraseña · rutas protegidas por rol · persistencia tras reiniciar contenedores · movimiento reducido.

### Fase 2 — Dashboard, personas, residentes, unidades
Entregables: CRUD de personas con fotos, cifrado de documento, unidades, grupos por año, asignaciones con historial, búsqueda y filtros con paginación en servidor, dashboard con indicadores reales (vacíos bien diseñados cuando aún no hay datos).
Pruebas: unicidad de documento, búsqueda, filtros, permisos de dato sensible auditados, estados vacíos, `break-ui` con nombres largos y datos extremos.

### Fase 3 — Reconocimiento facial
Entregables: worker de visión, cámaras virtuales desde video, detección múltiple, tracker, evaluación de calidad, registro de referencias faciales desde fotos, búsqueda pgvector, votación por track, clasificación (identificada / incierta / desconocida / inactiva / suspendida / error técnico), cola de revisión de dudosas.
Pruebas: varios rostros simultáneos, persona no registrada, foto de baja calidad rechazada, misma persona con distintas referencias, calibración de umbrales con curva de errores sobre el conjunto de prueba, funcionamiento sin cámara física.

### Fase 4 — Movimientos y puntos de acceso
Entregables: puntos de acceso, línea virtual configurable sobre la imagen de la cámara, regla de autorización, movimientos automáticos y manuales, `person_presence`, intervalo antiduplicado, historial con filtros y exportación.
Pruebas: cruce completo genera un movimiento; acercarse y retirarse no genera ninguno; persona que se queda en el umbral no duplica; dirección correcta; visitante fuera de horario → identificado pero no autorizado.

### Fase 5 — Alertas, cámaras, monitoreo
Entregables: alertas con asignación e historial, WebSocket en vivo, MediaMTX y vista de monitoreo con video + cajas, gestión de cámaras con verificación de conexión y detección de desconexiones.
Pruebas: cámara virtual detenida → alerta de desconexión; reconexión; alertas por tipo y prioridad; latencia de eventos.

### Fase 6 — Reportes, auditoría, retención
Entregables: reportes diario/semanal/mensual y por persona/punto/alertas/cámaras en PDF, Excel y CSV; visor de auditoría con verificación de integridad; proceso de retención y cola de borrado.
Pruebas: las del documento 05; manipulación manual de una fila de auditoría detectada; exportaciones respetan permisos y se auditan.

### Fase 7 — Integración, red, despliegue, documentación
Entregables: compose de producción, Caddy con certificado institucional, firewall, respaldos y restauración probada, monitoreo básico (salud de servicios, espacio en disco), manuales de instalación, operación y usuario.
Pruebas: acceso desde al menos 3 equipos distintos de la red (LAN y Wi-Fi), navegadores Chrome/Edge/Firefox, resoluciones 1366×768 a 2560×1440 y móvil, reinicio completo del servidor sin pérdida de datos, prueba de carga con el número real de puestos.

## 6.3 Orden de trabajo inmediato tras la aprobación

1. Fase 0 completa.
2. Esquema de BD de identidad y auditoría + migraciones.
3. API de autenticación con pruebas (antes de la interfaz).
4. Tokens de diseño, componentes base y el ojo con su máquina de estados (probado aislado).
5. Login conectado a la API real.
6. Usuarios y roles.
