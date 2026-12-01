import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { PageHeader, Panel } from '@/components/common'
import { Badge } from '@/components/ui/Badge'
import { cn } from '@/components/ui/cn'
import { useCan } from '@/features/auth/session'
import { api } from '@/lib/api'
import { CAMERA_STATUS, DIRECTION, ID_RESULT } from '@/lib/labels'
import { useLiveEvents, useLiveInvalidation, type LiveEvent } from '@/lib/live'
import type { Camera } from '@/lib/types2'

type FeedItem = { at: Date; text: string; tone: 'ok' | 'danger' | 'neutral' | 'accent' }

const time = new Intl.DateTimeFormat('es-BO', { timeStyle: 'medium', timeZone: 'America/La_Paz' })

export function MonitoringPage() {
  useLiveInvalidation()
  const can = useCan()
  const cams = useQuery({ queryKey: ['cameras'], queryFn: () => api<Camera[]>('/cameras'), refetchInterval: 15_000 })
  const [feed, setFeed] = useState<FeedItem[]>([])
  const [focus, setFocus] = useState<string | null>(null)

  useLiveEvents((e: LiveEvent) => {
    let item: FeedItem | null = null
    if (e.type === 'movement') {
      const who = (e.person as string | null) ?? 'Persona desconocida'
      item = { at: new Date(), text: `${DIRECTION[e.direction as string]}: ${who}`, tone: e.authorization === 'denied' ? 'danger' : e.authorization === 'authorized' ? 'ok' : 'neutral' }
    } else if (e.type === 'alert') {
      item = { at: new Date(), text: `Alerta #${e.number}: ${e.description}`, tone: 'danger' }
    } else if (e.type === 'recognition' && !e.crossed) {
      item = { at: new Date(), text: `Detectada sin cruzar: ${(e.person as string) ?? ID_RESULT[e.result as string]}`, tone: 'accent' }
    } else if (e.type === 'camera') {
      item = { at: new Date(), text: `${e.name}: ${CAMERA_STATUS[e.status as string]?.toLowerCase()}`, tone: e.status === 'online' ? 'ok' : 'danger' }
    }
    if (item) setFeed((f) => [item!, ...f].slice(0, 60))
  })

  const enabled = (cams.data ?? []).filter((c) => c.is_enabled)
  const shown = focus ? enabled.filter((c) => c.id === focus) : enabled

  return (
    <div className="mx-auto max-w-7xl">
      <PageHeader title="Monitoreo" description="Imagen en vivo con las detecciones del servicio de visión. El reconocimiento es automático: no hace falta presionar nada." />
      <div className="grid gap-6 xl:grid-cols-[1fr_320px]">
        <div>
          {enabled.length === 0 && (
            <p className="rounded-panel border border-dashed border-line-strong px-5 py-14 text-center text-sm text-muted">
              No hay cámaras activas. {can('cameras.manage') && <Link to="/camaras" className="text-accent hover:underline">Registra una cámara</Link>}
            </p>
          )}
          <div className={cn('grid gap-4', !focus && shown.length > 1 && 'lg:grid-cols-2')}>
            {shown.map((c) => (
              <figure key={c.id} className="overflow-hidden rounded-panel border border-line bg-surface">
                <button className="block w-full" onClick={() => setFocus(focus ? null : c.id)} aria-label={focus ? 'Ver todas las cámaras' : `Ampliar ${c.name}`}>
                  <LiveImage camera={c} />
                </button>
                <figcaption className="flex items-center justify-between gap-2 px-4 py-2.5 text-sm">
                  <span className="truncate"><span className="font-medium">{c.name}</span> <span className="text-muted">{c.access_point_name}</span></span>
                  <Badge tone={c.status === 'online' ? 'ok' : c.status === 'offline' ? 'danger' : 'neutral'}>{CAMERA_STATUS[c.status]}</Badge>
                </figcaption>
              </figure>
            ))}
          </div>
        </div>
        <Panel title="Eventos en vivo" className="self-start">
          {feed.length === 0 ? (
            <p className="px-5 py-8 text-center text-sm text-muted">Esperando eventos…</p>
          ) : (
            <ol className="max-h-[70vh] divide-y divide-line overflow-y-auto" aria-live="polite">
              {feed.map((f, i) => (
                <li key={`${f.at.getTime()}-${i}`} className="px-4 py-2.5 text-sm">
                  <span className="tabular mr-2 text-xs text-muted">{time.format(f.at)}</span>
                  <span className={cn(f.tone === 'danger' && 'text-danger', f.tone === 'ok' && 'text-ok')}>{f.text}</span>
                </li>
              ))}
            </ol>
          )}
        </Panel>
      </div>
    </div>
  )
}

function LiveImage({ camera }: { camera: Camera }) {
  const [failed, setFailed] = useState(0)
  if (camera.status === 'offline' && failed) {
    return <div className="grid aspect-video place-items-center bg-[#05070f] text-sm text-white/60">Sin señal{camera.last_error ? `: ${camera.last_error}` : ''}</div>
  }
  return (
    <img
      key={failed}
      src={`/api/cameras/${camera.id}/stream?r=${failed}`}
      alt={`Transmisión de ${camera.name}`}
      className="aspect-video w-full bg-[#05070f] object-contain"
      onError={() => setTimeout(() => setFailed((n) => n + 1), 3000)}
    />
  )
}
