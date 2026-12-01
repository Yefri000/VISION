# 3. Roles, permisos y flujo de autenticación

> Estado: **propuesta para revisión**. La matriz es un punto de partida; la asignación final es decisión institucional (D-06).

## 3.1 Modelo de autorización

- Cada endpoint declara el permiso que exige: `Depends(require("persons.edit"))`. Sin permiso → `403` y registro en auditoría si el permiso es sensible.
- Permisos efectivos = permisos del rol + `grant` individuales − `deny` individuales.
- El frontend recibe la lista de permisos efectivos en `/api/auth/me` y la usa **solo** para ocultar navegación y botones; la seguridad la aplica el servidor.
- Además del permiso, algunas reglas dependen del dato: no desactivar al último administrador, no modificarse el propio rol, no conceder permisos que uno mismo no tiene.

## 3.2 Catálogo de permisos

| Código | Descripción | Sensible |
|---|---|---|
| dashboard.view | Ver dashboard | |
| monitoring.view | Ver monitoreo en vivo (video + detecciones) | ✔ |
| recognition.view | Ver eventos de reconocimiento | |
| recognition.review | Confirmar o rechazar coincidencias dudosas | |
| persons.view | Ver fichas de personas | |
| persons.view_sensitive | Ver número de documento e información autorizada | ✔ |
| persons.create / persons.edit | Crear / editar personas | |
| persons.deactivate | Desactivar, suspender, reactivar | |
| persons.manage_faces | Gestionar fotografías y referencias faciales | ✔ |
| residents.view / residents.manage | Ver / gestionar unidades, grupos y asignaciones | |
| movements.view | Ver movimientos | |
| movements.manual | Registrar o corregir movimientos manualmente | |
| movements.export | Exportar movimientos | ✔ |
| alerts.view / alerts.manage | Ver / asignar, atender y resolver alertas | |
| cameras.view / cameras.manage | Ver estado / registrar y configurar cámaras | |
| visitors.view / visitors.manage | Ver / registrar visitantes y autorizaciones | |
| visitors.revoke | Revocar autorizaciones | |
| reports.view / reports.export | Ver / exportar reportes | ✔ |
| users.view / users.manage | Ver / crear, editar, desactivar usuarios | |
| users.manage_permissions | Cambiar rol y excepciones de permisos | ✔ |
| audit.view / audit.export | Ver / exportar auditoría | ✔ |
| settings.view / settings.manage | Ver / modificar configuración | |
| maintenance.view | Ver ejecuciones de retención y salud del sistema | |

## 3.3 Matriz de roles (propuesta)

✔ = concedido · — = no concedido

| Permiso | Administrador | Supervisor | Operador de control | Personal de gestión | Auditor |
|---|:-:|:-:|:-:|:-:|:-:|
| dashboard.view | ✔ | ✔ | ✔ | ✔ | ✔ |
| monitoring.view | ✔ | ✔ | ✔ | — | — |
| recognition.view | ✔ | ✔ | ✔ | — | ✔ |
| recognition.review | ✔ | ✔ | ✔ | — | — |
| persons.view | ✔ | ✔ | ✔ | ✔ | ✔ |
| persons.view_sensitive | ✔ | ✔ | — | ✔ | — |
| persons.create / edit | ✔ | ✔ | — | ✔ | — |
| persons.deactivate | ✔ | ✔ | — | ✔ | — |
| persons.manage_faces | ✔ | ✔ | — | ✔ | — |
| residents.view | ✔ | ✔ | ✔ | ✔ | ✔ |
| residents.manage | ✔ | — | — | ✔ | — |
| movements.view | ✔ | ✔ | ✔ | ✔ | ✔ |
| movements.manual | ✔ | ✔ | — | — | — |
| movements.export | ✔ | ✔ | — | ✔ | ✔ |
| alerts.view | ✔ | ✔ | ✔ | — | ✔ |
| alerts.manage | ✔ | ✔ | ✔ | — | — |
| cameras.view | ✔ | ✔ | ✔ | — | ✔ |
| cameras.manage | ✔ | — | — | — | — |
| visitors.view | ✔ | ✔ | ✔ | ✔ | ✔ |
| visitors.manage | ✔ | ✔ | ✔ | ✔ | — |
| visitors.revoke | ✔ | ✔ | — | ✔ | — |
| reports.view | ✔ | ✔ | — | ✔ | ✔ |
| reports.export | ✔ | ✔ | — | ✔ | ✔ |
| users.view | ✔ | — | — | — | ✔ |
| users.manage | ✔ | — | — | — | — |
| users.manage_permissions | ✔ | — | — | — | — |
| audit.view / export | ✔ | — | — | — | ✔ |
| settings.view | ✔ | ✔ | — | — | ✔ |
| settings.manage | ✔ | — | — | — | — |
| maintenance.view | ✔ | — | — | — | ✔ |

Principios aplicados: el operador atiende la puerta pero no exporta ni ve documentos; el auditor lee todo lo necesario para auditar y no modifica nada; nadie, ni el administrador, puede editar o borrar la auditoría.

## 3.4 Sesiones

- Token opaco de 256 bits en cookie `__Host-vision_session`: `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/`.
- En BD solo se guarda el hash del token; revocar = marcar `revoked_at`.
- CSRF: token sincronizado por sesión, enviado por el frontend en la cabecera `X-CSRF-Token` en toda petición que modifica datos; además se valida `Origin`.
- Caducidad propuesta: 30 min de inactividad, 12 h absoluta (D-12). El frontend avisa 2 min antes de la expiración por inactividad.
- Se revocan todas las sesiones de un usuario al: desactivarlo, cambiar su contraseña, restablecerla, cambiar su rol.
- "Recordar usuario" guarda **solo el nombre de usuario** en `localStorage` del dispositivo; nunca contraseña ni token. No extiende la sesión.

## 3.5 Flujo de autenticación

```mermaid
sequenceDiagram
    autonumber
    participant N as Navegador (login)
    participant A as API /auth/login
    participant T as auth_throttle
    participant DB as users / sessions
    participant L as audit_log

    N->>A: POST {identificador, contraseña} + Origin
    A->>A: normalizar identificador; validar formato
    A->>T: consultar bloqueos (cuenta+IP, IP, cuenta)
    alt bloqueado
        T-->>A: locked_until
        A->>L: auth.login_blocked
        A-->>N: 429 {retry_after_s} (mensaje genérico)
    else no bloqueado
        A->>DB: buscar usuario por username o email
        A->>A: verificar Argon2id (hash ficticio si no existe → tiempo constante)
        alt credenciales válidas y cuenta activa
            A->>T: reiniciar contadores cuenta+IP y cuenta
            A->>DB: crear sesión, last_login
            A->>L: auth.login_success
            A-->>N: 200 {usuario, permisos, must_change_password} + Set-Cookie
            Note over N: Ojo en verde → navegación a la ruta permitida
        else inválidas o cuenta desactivada
            A->>T: incrementar contadores
            A->>L: auth.login_failed (motivo real solo en auditoría)
            A-->>N: 401 "Usuario o contraseña incorrectos" (+ retry_after_s si alcanzó 3)
            Note over N: Ojo en rojo
        end
    end
```

Detalles:
- **Mismo mensaje y mismo tiempo de respuesta** para usuario inexistente, contraseña incorrecta y cuenta desactivada. El motivo real queda solo en auditoría.
- Si `must_change_password`, la sesión creada solo permite `/auth/change-password` hasta que la cambie.
- Al iniciar sesión se rota el token (previene fijación de sesión).
- Cierre de sesión: `POST /auth/logout` revoca en BD y borra la cookie.

## 3.6 Límite de intentos

Regla visible (requisito): **3 fallos consecutivos → 30 s de bloqueo**, con cuenta regresiva. El servidor es la autoridad: devuelve `retry_after_s` y rechaza cualquier intento antes de `locked_until`, aunque se manipule el JavaScript.

Tres contadores independientes en `auth_throttle`:

| Ámbito | Clave | Regla | Propósito |
|---|---|---|---|
| cuenta + IP | HMAC(usuario normalizado, IP) | 3 fallos → bloqueo 30 s. Se reinicia con un éxito. | Requisito principal. Solo afecta a quien está intentando desde esa IP. |
| IP | HMAC(IP) | p. ej. 20 fallos en 10 min → bloqueo progresivo de la IP (1, 5, 15 min) | Detiene a un atacante que prueba muchas cuentas. |
| cuenta | HMAC(usuario normalizado) | p. ej. 10 fallos en 15 min desde varias IP → **no se bloquea la cuenta**; se exige un desafío de prueba de trabajo autoalojado y se genera alerta `repeated_attempts` | Protege contra ataques distribuidos sin permitir que un tercero deje a la víctima sin acceso. |

- Los contadores existen también para identificadores que no corresponden a ninguna cuenta (no se revela existencia).
- Cada fallo y cada bloqueo se registran en auditoría (`auth.login_failed`, `auth.lockout`).
- Umbrales de IP y cuenta: valores propuestos, a confirmar (D-13). Se deben considerar PCs compartidas detrás de un NAT: el contador por IP es el motivo de usar bloqueo progresivo corto y no permanente.
- El desafío adicional se propone autoalojado (por ejemplo, prueba de trabajo tipo ALTCHA) para no depender de servicios externos; decisión pendiente (D-14).

## 3.7 Recuperación de contraseña

Dos vías; la institucional depende de que exista correo saliente (D-04).

**A. Autoservicio por correo (si hay SMTP institucional)**
1. `POST /auth/password-reset/request {identificador}` → siempre responde lo mismo: "Si la cuenta existe, recibirás instrucciones". Limitado por IP y por cuenta.
2. Si la cuenta existe y está activa: token aleatorio de 256 bits; se guarda su SHA-256 con caducidad de 30 min; se invalidan tokens anteriores; se envía enlace `https://<host>/restablecer#token`.
3. `POST /auth/password-reset/confirm {token, nueva}` → valida, marca `used_at`, guarda nuevo hash, **revoca todas las sesiones**, audita.

**B. Restablecimiento por administrador (siempre disponible)**
1. El administrador ejecuta "Restablecer contraseña" sobre el usuario.
2. El sistema genera una contraseña temporal aleatoria mostrada **una sola vez** al administrador (o un enlace de un solo uso), marca `must_change_password`, revoca sesiones, audita.

Política de contraseñas: mínimo 12 caracteres, sin reglas de composición forzada, comprobación contra lista local de contraseñas comunes y contra datos del propio usuario. Nunca se muestra ni se recupera una contraseña existente.

## 3.8 Controles transversales

- Validación con Pydantic en cada entrada; consultas parametrizadas (SQLAlchemy).
- Cabeceras: `Content-Security-Policy` estricta (sin `unsafe-inline` para scripts), `Strict-Transport-Security`, `X-Content-Type-Options`, `Referrer-Policy: no-referrer`, `Permissions-Policy`.
- Archivos (fotos, evidencias) se sirven por un endpoint que verifica permiso; nunca como estáticos públicos. Se valida tipo real del archivo y se re-codifican imágenes al subirlas.
- Acceso a datos sensibles (`persons.view_sensitive`, ver evidencias, exportar) se audita.
- Secretos (clave de cifrado de columnas, clave HMAC) en variables de entorno del servidor, fuera del repositorio y del respaldo de la BD.
