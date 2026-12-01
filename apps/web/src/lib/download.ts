import { ApiError } from './api'

/** Descarga un archivo generado por la API (reportes) y lo guarda con el nombre que indica el servidor. */
export async function downloadFile(path: string, params: Record<string, string | undefined>) {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v) qs.set(k, v)
  const res = await fetch(`/api${path}?${qs}`, { credentials: 'same-origin' })
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: 'No se pudo generar el archivo.' }))
    throw new ApiError(res.status, body)
  }
  const blob = await res.blob()
  const name = /filename="([^"]+)"/.exec(res.headers.get('content-disposition') ?? '')?.[1] ?? 'vision-reporte'
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
  return name
}
