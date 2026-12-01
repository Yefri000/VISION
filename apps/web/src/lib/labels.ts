export const CATEGORY_TONE: Record<string, 'accent' | 'ok' | 'neutral'> = { resident: 'accent', staff: 'ok', visitor: 'neutral' }

export const PERSON_STATUS: Record<string, string> = { active: 'Activa', inactive: 'Inactiva', suspended: 'Suspendida' }

export const DOC_TYPE: Record<string, string> = { ci: 'Cédula de identidad', passport: 'Pasaporte', other: 'Otro' }

export const DIRECTION: Record<string, string> = { in: 'Entrada', out: 'Salida' }

export const AUTH_RESULT: Record<string, string> = {
  authorized: 'Autorizado',
  denied: 'Denegado',
  not_evaluated: 'Sin evaluar',
}

export const ID_RESULT: Record<string, string> = {
  identified: 'Identificada',
  unknown: 'Desconocida',
  uncertain: 'Incierta',
  technical_error: 'Error técnico',
}

export const ALERT_TYPE: Record<string, string> = {
  unknown_person: 'Persona desconocida',
  inactive_person: 'Persona inactiva',
  suspended_person: 'Persona suspendida',
  uncertain_match: 'Coincidencia incierta',
  camera_offline: 'Cámara desconectada',
  processing_error: 'Error de procesamiento',
  repeated_attempts: 'Intentos repetidos',
  pending_review: 'Pendiente de revisión',
  unauthorized_entry: 'Ingreso no autorizado',
}

export const ALERT_STATUS: Record<string, string> = {
  open: 'Abierta',
  acknowledged: 'Reconocida',
  in_progress: 'En atención',
  resolved: 'Resuelta',
  dismissed: 'Descartada',
}

export const PRIORITY: Record<string, string> = { critical: 'Crítica', high: 'Alta', medium: 'Media', low: 'Baja' }

export const CAMERA_STATUS: Record<string, string> = {
  online: 'Conectada',
  offline: 'Desconectada',
  degraded: 'Inestable',
  disabled: 'Desactivada',
  unknown: 'Sin datos',
}

export const CAMERA_KIND: Record<string, string> = { rtsp: 'Cámara IP (RTSP)', usb: 'Cámara USB', file: 'Video de prueba' }

export const WEEKDAYS = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom']
