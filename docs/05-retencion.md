# 5. Política de conservación de tres meses

> Estado: **propuesta para revisión**. Regla obligatoria: cada registro operativo vence **tres meses después de su propia fecha de creación**.

## 5.1 Alcance

| Se elimina a los 3 meses | Se conserva (fuera de esta regla) |
|---|---|
| movements | persons, person_photos, face_references |
| recognition_events (detecciones, desconocidos) | users, roles, permisos, configuraciones |
| alerts + alert_actions | units, groups, resident_assignments |
| camera_status_events | access_points, cameras |
| evidence_files y sus archivos físicos | person_presence (estado actual, ver D-11) |
| | audit_log (política independiente, D-10) |
| | retention_runs (registro del propio proceso) |

`visit_authorizations` queda pendiente (D-09): no es historial de movimientos, pero contiene datos de terceros.

## 5.2 Cálculo de la fecha de vencimiento

- Cada tabla operativa tiene `expires_at timestamptz NOT NULL`, asignada por un trigger `BEFORE INSERT` en PostgreSQL:
  `expires_at := (created_at AT TIME ZONE 'America/La_Paz' + interval '3 months') AT TIME ZONE 'America/La_Paz'`
- Se calcula en la BD (no en la aplicación) para que ninguna ruta de inserción la omita. Un trigger `BEFORE UPDATE` impide modificarla.
- Ejemplos con aritmética de calendario de PostgreSQL:
  - 15 dic 2026 10:42 → 15 mar 2027 10:42
  - 30 nov 2026 → 28 feb 2027 (último día disponible del mes)
  - 31 may 2027 → 31 ago 2027
- No se elimina "por mes" ni "por trimestre": cada fila vence en su propio instante.

## 5.3 Proceso diario de mantenimiento

Ejecutado por el worker `maintenance` todos los días a las 03:00 (hora de La Paz, configurable), y también al arrancar si la última ejecución exitosa tiene más de 24 h.

```
1. Tomar lock exclusivo (pg_try_advisory_lock). Si otra instancia lo tiene → salir.
2. Crear fila en retention_runs (status = running, cutoff_at = now()).
3. Por cada tabla, en lotes de 5 000 filas, en transacciones cortas, en orden de dependencias:
     alerts (alert_actions caen por CASCADE)
     movements
     recognition_events
     camera_status_events
     evidence_files
   Para evidence_files: en la MISMA transacción que borra la fila, insertar su storage_key en
   file_deletion_queue. Así nunca queda un archivo sin registro que lo elimine.
4. Procesar file_deletion_queue: borrar archivo físico; marcar done_at.
   Si falla → attempts + 1, last_error; reintento en la siguiente pasada (backoff), alerta si attempts ≥ 5.
5. Barrido de huérfanos (semanal): archivos en /srv/vision/data/evidence sin fila en evidence_files
   y con antigüedad > 24 h → a la cola de borrado.
6. Cerrar retention_runs con conteos por tabla, archivos borrados, errores y estado
   (success / partial / failed). Registrar evento en audit_log (maintenance.retention_run).
7. Si status ≠ success → alerta processing_error visible para administrador.
```

Reglas complementarias:
- Una evidencia referenciada por un movimiento y una alerta comparte el mismo vencimiento (se crean juntas). Si una evidencia sigue referenciada por una fila aún vigente, la FK (`ON DELETE RESTRICT`) impide borrarla y el proceso la reintenta al día siguiente; nunca se rompe la integridad.
- Las tablas operativas grandes se particionan por mes de `created_at`. Cuando **todas** las filas de una partición ya vencieron, se elimina la partición completa (más rápido); hasta entonces se borra fila a fila. El resultado es idéntico: ninguna fila vive más que su `expires_at`.
- Las consultas de la aplicación filtran además `expires_at > now()`, de modo que un registro vencido no se muestra aunque el proceso del día aún no haya corrido.
- Los reportes exportados (PDF/Excel/CSV) se guardan temporalmente en el servidor y se eliminan a las 24 h; una vez descargados quedan bajo responsabilidad de quien los exportó (D-17).

## 5.4 Copias de seguridad y réplicas

- Una réplica en streaming recibe los `DELETE` inmediatamente: no requiere acción adicional.
- Los respaldos sí contienen datos vencidos. Propuesta: respaldos diarios con retención de **7 días** (D-18). Así ningún dato operativo sobrevive más de 3 meses + 7 días en ningún soporte, y el plazo queda documentado.
- Si se restaura un respaldo, el proceso de retención se ejecuta inmediatamente después de la restauración y antes de abrir el sistema a usuarios.
- El almacenamiento de archivos se respalda con la misma retención y se cifra.

## 5.5 Interacción con otras funciones

- **Personas dentro de la institución:** el indicador del dashboard se calcula desde `person_presence`, no desde el historial, para que no cambie al vencer movimientos antiguos. Si alguien entró hace más de 3 meses y no hay salida registrada, seguirá figurando dentro: se propone revisión manual de "presencias prolongadas" (D-11).
- **Alertas abiertas:** una alerta abierta a punto de vencer genera aviso a su responsable 7 días antes. Si la institución necesita conservar evidencia por una investigación (retención legal), habrá que aprobar una excepción formal (D-19); el sistema **no** la implementa por defecto.

## 5.6 Pruebas específicas

- Reloj inyectable en el backend (`core/clock`) para simular fechas.
- Casos: vencimiento exacto al segundo, fin de mes (30 nov, 31 may, 29 feb), registros a ambos lados del corte, fallo al borrar archivo y reintento, ejecución concurrente bloqueada, partición completa vencida, restauración de respaldo seguida de limpieza, ausencia de huérfanos tras la ejecución.
