# Manual de uso

Cada persona ve solo los módulos que su rol permite. La seguridad la aplica el servidor.

## Iniciar sesión

1. Abre la dirección de VISION en el navegador.
2. Escribe tu usuario o correo y tu contraseña.
3. Si es tu primer acceso, VISION te pedirá crear una contraseña propia (mínimo 12 caracteres).

Tras 3 intentos fallidos el acceso se pausa 30 segundos. Si olvidaste tu contraseña, pide a un administrador que la restablezca: recibirás una contraseña temporal de un solo uso.

## Operador de control

- **Monitoreo**: imagen en vivo de las cámaras con un recuadro por rostro: verde (identificada y activa), ámbar (coincidencia incierta), rojo (desconocida, inactiva o suspendida). A la derecha, los eventos en tiempo real.
- **Alertas**: ordenadas por prioridad. Abre una alerta para verla con su evidencia, reconocerla, atenderla y resolverla (resolver o descartar exige un comentario).
- **Reconocimiento facial → Pendientes de revisión**: compara el rostro con la persona propuesta. "Confirmar identidad" asocia el movimiento a esa persona; "No es esta persona" lo deja como desconocido.
- **Visitantes**: registra visitantes, toma su foto de referencia y crea su autorización (vigencia, horario, días y puntos de acceso).

## Personal de gestión

- **Personas**: alta y edición de fichas, cambio de estado (inactiva o suspendida exigen motivo), fotografías de referencia desde la cámara del equipo, desde una cámara de VISION o desde un archivo.
- **Residentes**: unidades y grupos por año; la asignación de cada residente se hace desde su ficha.
- **Reportes**: elige el tipo, el periodo y el formato (PDF, Excel o CSV).

## Supervisor

Todo lo anterior más registro manual de movimientos (con motivo), exportaciones y revisión de coincidencias.

## Auditor

Consulta de movimientos, alertas, reportes y **Auditoría**, con verificación de integridad de la cadena. No modifica datos.

## Administrador

- **Usuarios y roles**: crear, editar, desactivar, restablecer contraseñas, excepciones de permisos y eliminación definitiva (la auditoría conserva el historial).
- **Cámaras**: puntos de acceso, cámaras (USB, RTSP o video de prueba) y la línea virtual: arrastra sus extremos sobre la imagen y verifica que la flecha "Adentro" apunte hacia la institución.
- **Configuración**: umbrales de reconocimiento, intervalo antiduplicado y tiempo de desconexión de cámaras; historial de la depuración de 3 meses.

## Conservación de datos

Movimientos, detecciones, alertas y evidencias se eliminan automáticamente **tres meses después de su creación**, uno por uno. Las fichas de personas, usuarios y configuración no se eliminan por esta regla.
