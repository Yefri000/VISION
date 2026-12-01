/** Cliente HTTP de VISION: cookies de sesión, token CSRF y errores con forma única. */

let csrfToken = ''

export function setCsrfToken(token: string) {
  csrfToken = token
}

export type FieldError = { field: string | null; message: string }

export class ApiError extends Error {
  readonly status: number
  readonly code?: string
  readonly body: Record<string, unknown>
  readonly fieldErrors: FieldError[]

  constructor(status: number, body: Record<string, unknown>) {
    const detail = body.detail
    const message =
      typeof detail === 'string'
        ? detail
        : detail && typeof detail === 'object' && 'message' in detail
          ? String((detail as { message: string }).message)
          : 'No se pudo completar la acción.'
    super(message)
    this.status = status
    this.body = body
    this.code = typeof body.code === 'string' ? body.code : undefined
    const errors: FieldError[] = Array.isArray(body.errors) ? (body.errors as FieldError[]) : []
    if (detail && typeof detail === 'object' && 'field' in detail) {
      errors.push(detail as FieldError)
    }
    if (typeof body.field === 'string') errors.push({ field: body.field, message })
    this.fieldErrors = errors
  }
}

type Options = { method?: string; body?: unknown; params?: Record<string, string | number | undefined> }

export async function api<T>(path: string, { method = 'GET', body, params }: Options = {}): Promise<T> {
  let url = `/api${path}`
  if (params) {
    const qs = new URLSearchParams()
    for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== '') qs.set(k, String(v))
    const s = qs.toString()
    if (s) url += `?${s}`
  }
  const headers: Record<string, string> = { Accept: 'application/json' }
  const isForm = body instanceof FormData
  if (body !== undefined && !isForm) headers['Content-Type'] = 'application/json'
  if (method !== 'GET' && csrfToken) headers['X-CSRF-Token'] = csrfToken

  let res: Response
  try {
    res = await fetch(url, {
      method,
      headers,
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
      credentials: 'same-origin',
    })
  } catch {
    throw new ApiError(0, { detail: 'No hay conexión con el servidor VISION. Revisa la red e inténtalo de nuevo.' })
  }
  if (res.status === 204) return undefined as T
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    if (res.status === 401 && path !== '/auth/login' && path !== '/auth/me') {
      window.dispatchEvent(new CustomEvent('vision:session-expired'))
    }
    throw new ApiError(res.status, data)
  }
  return data as T
}
