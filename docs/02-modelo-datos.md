# 2. Modelo entidad-relación y diccionario de datos

> Estado: **propuesta para revisión**. Convenciones: PK `id uuid` (UUIDv7, ordenable en el tiempo), `created_at`/`updated_at timestamptz`, nombres en inglés en la BD y en español en la interfaz. Zona horaria de presentación: `America/La_Paz`; almacenamiento siempre en UTC.

## 2.1 Diagrama entidad-relación

```mermaid
erDiagram
    ROLES ||--o{ USERS : "asigna"
    ROLES ||--o{ ROLE_PERMISSIONS : ""
    PERMISSIONS ||--o{ ROLE_PERMISSIONS : ""
    USERS ||--o{ USER_PERMISSION_OVERRIDES : ""
    PERMISSIONS ||--o{ USER_PERMISSION_OVERRIDES : ""
    USERS ||--o{ SESSIONS : "abre"
    USERS ||--o{ PASSWORD_RESET_TOKENS : ""
    USERS ||--o{ AUDIT_LOG : "actor"

    PERSON_CATEGORIES ||--o{ PERSONS : "clasifica"
    PERSONS ||--o{ PERSON_PHOTOS : ""
    PERSONS ||--o{ FACE_REFERENCES : ""
    PERSON_PHOTOS ||--o| FACE_REFERENCES : "origen"
    UNITS ||--o{ GROUPS : ""
    GROUPS ||--o{ RESIDENT_ASSIGNMENTS : ""
    PERSONS ||--o{ RESIDENT_ASSIGNMENTS : ""
    PERSONS ||--o{ VISIT_AUTHORIZATIONS : "visitante"
    PERSONS ||--o{ VISIT_AUTHORIZATIONS : "responsable"
    ACCESS_POINTS ||--o{ VISIT_AUTHORIZATIONS : ""

    ACCESS_POINTS ||--o{ CAMERAS : ""
    CAMERAS ||--o{ CAMERA_STATUS_EVENTS : ""
    CAMERAS ||--o{ RECOGNITION_EVENTS : ""
    PERSONS ||--o{ RECOGNITION_EVENTS : "candidato"
    RECOGNITION_EVENTS ||--o| MOVEMENTS : "origina"
    PERSONS ||--o{ MOVEMENTS : ""
    ACCESS_POINTS ||--o{ MOVEMENTS : ""
    PERSONS ||--o| PERSON_PRESENCE : "estado actual"

    ALERTS ||--o{ ALERT_ACTIONS : "historial"
    PERSONS ||--o{ ALERTS : ""
    ACCESS_POINTS ||--o{ ALERTS : ""
    USERS ||--o{ ALERTS : "responsable"

    EVIDENCE_FILES ||--o{ RECOGNITION_EVENTS : ""
    EVIDENCE_FILES ||--o{ MOVEMENTS : ""
    EVIDENCE_FILES ||--o{ ALERTS : ""
    EVIDENCE_FILES ||--o| FILE_DELETION_QUEUE : ""

    RETENTION_RUNS
    AUTH_THROTTLE
    SYSTEM_SETTINGS
```

Grupos de tablas:

| Grupo | Tablas | ¿Afectadas por retención de 3 meses? |
|---|---|---|
| Identidad y acceso | users, roles, permissions, role_permissions, user_permission_overrides, sessions, password_reset_tokens, auth_throttle | No (sessions/tokens caducan por su propia política) |
| Personas | person_categories, persons, person_photos, face_references, units, groups, resident_assignments, person_presence | No |
| Visitantes | visit_authorizations | **Pendiente** (D-09) |
| Infraestructura | access_points, cameras, camera_status_events | camera_status_events: sí |
| Operación | recognition_events, movements, alerts, alert_actions, evidence_files | **Sí** |
| Sistema | audit_log, retention_runs, file_deletion_queue, system_settings | audit_log: política independiente (D-10) |

## 2.2 Diccionario de datos

Tipos: `uuid`, `text`, `citext` (texto sin distinción de mayúsculas), `timestamptz`, `jsonb`, `vector(n)`, `bytea`. **NN** = NOT NULL.

### users — cuentas del sistema
| Columna | Tipo | Restricciones | Descripción |
|---|---|---|---|
| id | uuid | PK | |
| username | citext | NN, UNIQUE | Nombre de usuario normalizado (minúsculas, sin espacios). |
| email | citext | NN, UNIQUE | Correo institucional. |
| full_name | text | NN, 2–150 car. | |
| role_id | uuid | NN, FK roles | Un rol por usuario (requisito). |
| password_hash | text | NN | Argon2id con parámetros codificados en el hash. |
| must_change_password | boolean | NN, def. true | Obliga a cambiar la contraseña temporal. |
| status | enum `active`,`disabled` | NN | |
| password_changed_at | timestamptz | | Sesiones anteriores se invalidan respecto a esta fecha. |
| last_login_at | timestamptz | | |
| last_login_ip | inet | | |
| created_by | uuid | FK users | |
| disabled_at / disabled_by | timestamptz / uuid | | |
| deleted_at | timestamptz | | Eliminación lógica; datos personales anonimizados si se elimina. |

Regla en BD + servicio: no se puede desactivar, eliminar ni cambiar de rol al **último administrador activo** (verificado en transacción con `SELECT … FOR UPDATE`).

### roles / permissions / role_permissions / user_permission_overrides
| Tabla | Columnas clave | Notas |
|---|---|---|
| roles | id, code (UNIQUE: `admin`,`supervisor`,`operator`,`management`,`auditor`), name, description, is_system | Roles de sistema no se eliminan. |
| permissions | id, code (UNIQUE, ej. `persons.edit`), module, description, is_sensitive | Catálogo cargado por migración, no editable desde la UI. |
| role_permissions | role_id, permission_id | PK compuesta. |
| user_permission_overrides | user_id, permission_id, effect (`grant`/`deny`), reason NN, granted_by, created_at | Excepciones individuales auditadas. `deny` prevalece. |

### sessions
| Columna | Tipo | Descripción |
|---|---|---|
| id | uuid | |
| token_hash | bytea UNIQUE | SHA-256 del token opaco enviado en la cookie. El token en claro nunca se guarda. |
| user_id | uuid FK | |
| csrf_secret | bytea | |
| created_at, last_seen_at, idle_expires_at, absolute_expires_at | timestamptz | |
| ip, user_agent | inet, text | |
| revoked_at, revoked_reason | timestamptz, text | `logout`, `admin`, `password_change`, `disabled`, `expired`. |

### auth_throttle — limitación de intentos (ver doc. 03)
| Columna | Tipo | Descripción |
|---|---|---|
| scope | enum `account_ip`,`ip`,`account` | |
| key_hash | bytea | HMAC del identificador (usuario normalizado y/o IP). Existe aunque el usuario no exista. |
| failures | int | Fallos consecutivos en la ventana. |
| window_started_at | timestamptz | |
| locked_until | timestamptz | Validado en servidor. |
| | | PK (scope, key_hash). |

### password_reset_tokens
| Columna | Tipo | Descripción |
|---|---|---|
| id | uuid | |
| user_id | uuid FK | |
| token_hash | bytea UNIQUE | SHA-256 del token de 256 bits. |
| expires_at | timestamptz | 30 min (propuesto). |
| used_at | timestamptz | Un solo uso. |
| requested_ip | inet | |
| origin | enum `self_service`,`admin` | |

### person_categories
`id`, `code` UNIQUE (`resident`, `staff`, `visitor`, …), `name`, `requires_unit` boolean. Las categorías definitivas son decisión institucional (D-07).

### persons — ficha permanente
| Columna | Tipo | Restricciones | Descripción |
|---|---|---|---|
| id | uuid | PK | |
| institutional_code | citext | UNIQUE, nullable | Código institucional (no aplica a visitantes). |
| first_names, last_names | text | NN | |
| document_type | enum | NN | CI, pasaporte, otro. |
| document_number_enc | bytea | NN | Cifrado (pgcrypto/clave en servidor). |
| document_number_hash | bytea | UNIQUE con document_type | HMAC para búsqueda exacta y unicidad sin descifrar. |
| category_id | uuid | NN, FK | |
| status | enum `active`,`inactive`,`suspended` | NN | |
| status_reason | text | | Obligatorio si suspendido. |
| primary_photo_id | uuid | FK person_photos | |
| extra | jsonb | | Solo campos autorizados definidos en settings (D-08). |
| biometric_consent_at | timestamptz | | Pendiente de política (D-05). |
| created_by, updated_by | uuid | | |

### person_photos
`id`, `person_id`, `storage_key` (ruta privada), `sha256`, `mime`, `width`, `height`, `uploaded_by`, `created_at`, `is_active`.

### face_references — referencias faciales
| Columna | Tipo | Descripción |
|---|---|---|
| id | uuid | |
| person_id | uuid FK | |
| photo_id | uuid FK | Foto de la que se extrajo. |
| model_code | text NN | Ej. `sface-2021dec`. Permite convivir con otro modelo y reprocesar. |
| embedding | vector(128) | Dimensión según modelo (SFace = 128). Índice HNSW coseno. |
| quality_score | real | Calidad medida al registrar; referencias bajo el mínimo se rechazan. |
| is_active | boolean | |

### units / groups / resident_assignments
| Tabla | Columnas | Notas |
|---|---|---|
| units | id, code UNIQUE, name, description, is_active | Unidad institucional. |
| groups | id, unit_id FK, name, academic_year int, is_active | UNIQUE (unit_id, name, academic_year). |
| resident_assignments | id, person_id, group_id, valid_from date, valid_to date null, assigned_by | Una asignación vigente por persona (índice único parcial `WHERE valid_to IS NULL`). Historial preservado. |

### visit_authorizations
| Columna | Tipo | Descripción |
|---|---|---|
| id | uuid | |
| visitor_person_id | uuid FK persons | La persona visitante (categoría visitante). |
| host_person_id | uuid FK persons | Responsable. |
| reason | text NN | Motivo. |
| valid_from, valid_until | timestamptz NN | CHECK valid_until > valid_from. |
| daily_window | jsonb | Horario permitido opcional (días, hora inicio/fin). |
| access_point_ids | uuid[] / tabla puente | Puntos permitidos. |
| status | enum `active`,`revoked`,`expired` | |
| revoked_at, revoked_by, revoke_reason | | |

### access_points
`id`, `code` UNIQUE, `name`, `location`, `type` (`pedestrian`,`vehicular`), `is_active`, `dedupe_seconds` (intervalo antiduplicado, null = valor global).

### cameras
| Columna | Tipo | Descripción |
|---|---|---|
| id | uuid | |
| name | text NN | |
| access_point_id | uuid FK | |
| kind | enum `rtsp`,`virtual_file`,`usb` | Las virtuales leen un video de `test-assets/videos`. |
| stream_url_enc | bytea | URL con credenciales, cifrada. Nunca se devuelve completa al navegador. |
| location | text | |
| crossing_line | jsonb | Dos puntos normalizados [0..1] + qué lado es "entrada". |
| roi | jsonb | Región de interés opcional. |
| processing_fps | smallint | |
| is_enabled | boolean | |
| status | enum `online`,`offline`,`degraded`,`disabled` | Actualizado por mantenimiento/worker. |
| last_seen_at | timestamptz | |

### camera_status_events (operativo, 3 meses)
`id`, `camera_id`, `status`, `detail`, `created_at`, `expires_at`.

### recognition_events (operativo, 3 meses)
Un registro por **track consolidado**, no por fotograma.

| Columna | Tipo | Descripción |
|---|---|---|
| id | uuid | |
| camera_id | uuid FK | |
| track_ref | text | Identificador de track en el worker. |
| first_seen_at, last_seen_at | timestamptz | |
| candidate_person_id | uuid FK null | Mejor candidato. |
| similarity | real | |
| quality | real | |
| result | enum `identified`,`unknown`,`uncertain`,`technical_error` | Resultado de identificación. |
| person_status_at_event | enum | Copia del estado (activo/inactivo/suspendido) en el momento. |
| crossed_line | boolean | |
| evidence_id | uuid FK null | Recorte/fotograma. |
| review_status | enum `none`,`pending`,`confirmed`,`rejected` | Para coincidencias dudosas. |
| reviewed_by, reviewed_at | | |
| created_at, **expires_at** | timestamptz | `expires_at` = `created_at + 3 meses` (doc. 05). |

### movements (operativo, 3 meses)
| Columna | Tipo | Descripción |
|---|---|---|
| id | uuid | |
| person_id | uuid FK null | Null si desconocido. |
| direction | enum `in`,`out` | |
| occurred_at | timestamptz NN | Momento del cruce. |
| access_point_id, camera_id | uuid FK | |
| recognition_event_id | uuid FK null | |
| identification_result | enum (igual que arriba) | |
| authorization_result | enum `authorized`,`denied`,`not_evaluated` | |
| authorization_reason | text | Ej. "persona suspendida", "visita fuera de horario". |
| source | enum `automatic`,`manual` | Manual exige permiso y motivo. |
| evidence_id | uuid FK null | |
| created_by | uuid FK null | Solo manuales. |
| created_at, **expires_at** | timestamptz | |

Índices: (occurred_at DESC), (person_id, occurred_at DESC), (access_point_id, occurred_at DESC), (expires_at). Particionado mensual por `created_at` para acelerar consultas y mantenimiento.

### person_presence — estado actual derivado
`person_id` PK, `inside` boolean, `last_movement_at`, `last_access_point_id`. Se actualiza en la misma transacción que crea el movimiento. No es historial: sobrevive a la retención (ver D-11).

### alerts (operativo, 3 meses) y alert_actions
| Columna | Tipo | Descripción |
|---|---|---|
| id | uuid | Identificador. Se muestra también un código corto legible. |
| type | enum `unknown_person`,`inactive_person`,`suspended_person`,`uncertain_match`,`camera_offline`,`processing_error`,`repeated_attempts`,`pending_review` | |
| priority | enum `low`,`medium`,`high`,`critical` | Valor por defecto por tipo, configurable. |
| status | enum `open`,`acknowledged`,`in_progress`,`resolved`,`dismissed` | |
| description | text | |
| person_id, access_point_id, camera_id, recognition_event_id | uuid null | |
| evidence_id | uuid null | |
| assigned_to | uuid FK users null | Responsable. |
| created_at, resolved_at, **expires_at** | timestamptz | |

`alert_actions`: `id`, `alert_id` (ON DELETE CASCADE), `actor_id`, `action` (`assign`,`acknowledge`,`comment`,`resolve`,`dismiss`,`reopen`), `comment`, `created_at`.

### evidence_files (operativo, 3 meses)
`id`, `storage_key` UNIQUE, `sha256`, `mime`, `size_bytes`, `kind` (`face_crop`,`frame`,`clip`), `created_at`, `expires_at`, `deleted_at`.

### file_deletion_queue
`id`, `storage_key`, `reason` (`retention`,`manual`,`orphan`), `enqueued_at`, `attempts`, `last_error`, `done_at`. Garantiza que un archivo se borre aunque falle el primer intento.

### audit_log — auditoría inmutable
| Columna | Tipo | Descripción |
|---|---|---|
| id | bigint identity | Secuencial (detecta huecos). |
| occurred_at | timestamptz | |
| actor_user_id | uuid null | Null para eventos del sistema o intentos anónimos. |
| actor_label | text | Copia del nombre de usuario (sobrevive a eliminación). |
| action | text | Ej. `auth.login_failed`, `users.disable`, `persons.view_sensitive`. |
| entity_type, entity_id | text, text | |
| ip, user_agent | inet, text | |
| details | jsonb | Cambios (antes/después) sin secretos. |
| prev_hash, hash | bytea | `hash = SHA-256(prev_hash ‖ fila canónica)`. |

Protección: el rol de BD de la aplicación solo tiene `INSERT`/`SELECT`; triggers rechazan `UPDATE`/`DELETE`; el worker de mantenimiento verifica la cadena a diario y genera alerta si se rompe.

### retention_runs
`id`, `started_at`, `finished_at`, `status` (`running`,`success`,`partial`,`failed`), `cutoff_at`, `counts` jsonb (por tabla), `files_deleted`, `errors` jsonb, `attempt`.

### system_settings
`key` PK, `value` jsonb, `updated_by`, `updated_at`. Ej.: umbrales de reconocimiento, intervalos antiduplicado, duración de sesiones, prioridades por tipo de alerta.
