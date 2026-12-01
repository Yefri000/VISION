# Operación y mantenimiento

## Procesos

| Proceso | Comando | Si se detiene |
|---|---|---|
| API e interfaz | `uvicorn vision.entrypoints.api:app` (o contenedor `api` + `web`) | Nadie puede usar el sistema; las sesiones se conservan y la interfaz se reconecta sola |
| Servicio de visión | `vision-worker` | No hay reconocimiento ni movimientos automáticos; a los 30 s las cámaras pasan a "Desconectada" y se genera una alerta |
| Mantenimiento | `vision-maintenance` | No corre la depuración diaria; al reiniciar, si pasaron más de 24 h, se ejecuta de inmediato |

Solo puede correr una instancia de mantenimiento (bloqueo en PostgreSQL).

## Tareas automáticas

| Tarea | Frecuencia |
|---|---|
| Salud de cámaras (desconexión → alerta; reconexión → cierre de la alerta) | cada 15 s |
| Reintento de borrado de archivos pendientes | cada hora |
| Depuración de registros con más de 3 meses + archivos + huérfanos | diaria, 03:00 (hora de La Paz) |
| Verificación de la cadena de auditoría | diaria, 03:00 |
| Limpieza de sesiones y contadores de intentos antiguos | diaria, 03:00 |

El resultado de cada depuración se ve en **Configuración → Depuración automática**. Un resultado distinto de "Correcta" genera una alerta.

## Comandos útiles

```powershell
backend\.venv\Scripts\vision.exe verify-audit
```

```powershell
backend\.venv\Scripts\vision.exe retention-now
```

```powershell
backend\.venv\Scripts\vision.exe create-admin USUARIO CORREO "NOMBRE COMPLETO"
```

Si se pierde el acceso de todos los administradores, `create-admin` crea uno nuevo desde el servidor (queda en la auditoría).

## Calibración del reconocimiento

Los umbrales iniciales (identificar 0,42; incierta 0,33; calidad 0,35) son propuestas. Para calibrarlos:

1. Registrar 2–3 fotos de referencia por persona de prueba, con distinta luz.
2. Hacer pasar a personas registradas y no registradas por cada cámara en condiciones reales (día, noche, contraluz).
3. En **Reconocimiento facial → Todos los eventos**, revisar la similitud de los aciertos y de los desconocidos.
4. Ajustar en **Configuración**: subir el umbral de identificación si hay confusiones; bajarlo si hay demasiadas coincidencias inciertas de personas registradas.

## Problemas frecuentes

| Síntoma | Causa probable | Qué hacer |
|---|---|---|
| Cámara "Desconectada" | URL RTSP, credenciales o red | "Verificar conexión" en Cámaras; revisar que el servidor llega a la VLAN de cámaras |
| Todos aparecen como "Desconocida" | Sin referencias o fotos de baja calidad | Revisar la ficha: cada persona necesita al menos una referencia |
| No se registran entradas | La línea no está donde pasan las personas | Configurar la cámara y mover la línea; la flecha debe apuntar hacia adentro |
| Advertencia de certificado | La CA no está instalada en el cliente | Instalar la CA raíz (ver despliegue) |
| "Demasiados intentos" | 3 fallos desde ese equipo | Esperar 30 s; los fallos quedan en Auditoría |
