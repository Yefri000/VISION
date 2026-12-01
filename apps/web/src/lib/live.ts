import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'

export type LiveEvent = { type: string; [k: string]: unknown }

type Listener = (e: LiveEvent) => void
const listeners = new Set<Listener>()
let socket: WebSocket | null = null
let retry = 0
let timer = 0

function connect() {
  if (socket && socket.readyState <= 1) return
  const proto = location.protocol === 'https:' ? 'wss' : 'ws'
  socket = new WebSocket(`${proto}://${location.host}/api/ws`)
  socket.onopen = () => {
    retry = 0
  }
  socket.onmessage = (m) => {
    try {
      const ev = JSON.parse(m.data) as LiveEvent
      listeners.forEach((l) => l(ev))
    } catch {
      /* mensaje no válido */
    }
  }
  socket.onclose = (e) => {
    socket = null
    if (e.code === 4401 || listeners.size === 0) return
    retry = Math.min(retry + 1, 6)
    timer = window.setTimeout(connect, 1000 * 2 ** retry)
  }
}

/** Suscribe a los eventos en vivo del servidor (movimientos, alertas, cámaras). */
export function useLiveEvents(onEvent: Listener) {
  const ref = useRef(onEvent)
  ref.current = onEvent
  useEffect(() => {
    const l: Listener = (e) => ref.current(e)
    listeners.add(l)
    connect()
    return () => {
      listeners.delete(l)
      if (listeners.size === 0) {
        window.clearTimeout(timer)
        socket?.close()
        socket = null
      }
    }
  }, [])
}

/** Mantiene actualizadas las consultas afectadas por eventos en vivo. */
export function useLiveInvalidation() {
  const qc = useQueryClient()
  useLiveEvents((e) => {
    if (e.type === 'movement') ['movements', 'dashboard', 'persons'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
    if (e.type === 'alert' || e.type === 'alert_update') ['alerts', 'dashboard', 'alerts-count'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
    if (e.type === 'recognition') ['recognition', 'dashboard'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
    if (e.type === 'camera') ['cameras', 'dashboard'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
  })
}
