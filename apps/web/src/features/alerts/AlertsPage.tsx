import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { DataTable, FilterSelect, PageHeader, Pager, SecureImage, Segmented } from '@/components/common'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Dialog } from '@/components/ui/Dialog'
import { inputClass, SelectField } from '@/components/ui/Field'
import { cn } from '@/components/ui/cn'
import { useCan } from '@/features/auth/session'
import { api } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import { ALERT_STATUS, ALERT_TYPE, PRIORITY } from '@/lib/labels'
import { useLiveInvalidation } from '@/lib/live'
import type { Page } from '@/lib/types'
import type { Alert } from '@/lib/types2'

const PRIORITY_TONE: Record<string, 'danger' | 'accent' | 'neutral'> = { critical: 'danger', high: 'danger', medium: 'accent', low: 'neutral' }
const ACTION_LABEL: Record<string, string> = {
  acknowledge: 'Reconoció', start: 'Inició la atención', assign: 'Asignó', comment: 'Comentó', resolve: 'Resolvió', dismiss: 'Descartó', reopen: 'Reabrió',
}

export function AlertsPage() {
  useLiveInvalidation()
  const [state, setState] = useState<'pending' | 'closed'>('pending')
  const [type, setType] = useState('')
  const [priority, setPriority] = useState('')
  const [mine, setMine] = useState(false)
  const [page, setPage] = useState(1)
  const [open, setOpen] = useState<string | null>(null)
  useEffect(() => setPage(1), [state, type, priority, mine])
  const list = useQuery({
    queryKey: ['alerts', { state, type, priority, mine, page }],
    queryFn: () => api<Page<Alert>>('/alerts', { params: { state, type, priority, mine: mine ? 'true' : undefined, page, page_size: 25 } }),
    placeholderData: keepPreviousData,
  })
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Alertas" description="Ordenadas por prioridad. Llegan en tiempo real desde el reconocimiento, las cámaras y los controles de acceso." />
      <Segmented label="Estado de las alertas" value={state} onChange={setState} options={[['pending', 'Pendientes'], ['closed', 'Cerradas']]} />
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <FilterSelect label="Tipo" value={type} onChange={setType}>
          <option value="">Todos los tipos</option>
          {Object.entries(ALERT_TYPE).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </FilterSelect>
        <FilterSelect label="Prioridad" value={priority} onChange={setPriority}>
          <option value="">Todas las prioridades</option>
          {Object.entries(PRIORITY).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </FilterSelect>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} className="size-4 accent-[var(--accent)]" />
          Asignadas a mí
        </label>
      </div>
      <div className="mt-4">
        <DataTable
          minWidth={820}
          head={<><th className="w-20">N.º</th><th>Alerta</th><th>Prioridad</th><th>Lugar</th><th>Fecha</th><th>Estado</th></>}
          loading={list.isPending}
          error={list.error}
          fetching={list.isFetching}
          empty={list.data?.items.length === 0 ? { title: state === 'pending' ? 'No hay alertas pendientes' : 'No hay alertas cerradas', hint: state === 'pending' ? 'Todo en orden por ahora.' : undefined } : null}
        >
          {list.data?.items.map((a) => (
            <tr key={a.id} className="cursor-pointer hover:bg-surface-2/60" onClick={() => setOpen(a.id)}>
              <td className="tabular px-4 py-2.5 text-muted">#{a.number}</td>
              <td className="max-w-80 px-4 py-2.5">
                <p className="font-medium">{ALERT_TYPE[a.type]}</p>
                <p className="truncate text-xs text-muted">{a.description}</p>
              </td>
              <td className="px-4 py-2.5"><Badge tone={PRIORITY_TONE[a.priority]}>{PRIORITY[a.priority]}</Badge></td>
              <td className="px-4 py-2.5 text-muted">{a.access_point_name ?? a.camera_name ?? '—'}</td>
              <td className="tabular whitespace-nowrap px-4 py-2.5 text-muted">{formatDateTime(a.created_at)}</td>
              <td className="px-4 py-2.5">
                {ALERT_STATUS[a.status]}
                {a.assigned_name && <span className="block text-xs text-muted">{a.assigned_name}</span>}
              </td>
            </tr>
          ))}
        </DataTable>
        {list.data && <Pager page={page} pageSize={25} total={list.data.total} onPage={setPage} />}
      </div>
      <AlertDialog id={open} onClose={() => setOpen(null)} />
    </div>
  )
}

function AlertDialog({ id, onClose }: { id: string | null; onClose: () => void }) {
  const can = useCan()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['alerts', 'detail', id], queryFn: () => api<Alert>(`/alerts/${id}`), enabled: id !== null })
  const people = useQuery({ queryKey: ['alert-assignees'], queryFn: () => api<{ id: string; name: string }[]>('/alerts-assignees'), enabled: id !== null && can('alerts.manage') })
  const [comment, setComment] = useState('')
  const [busy, setBusy] = useState('')
  useEffect(() => setComment(''), [id])
  const a = q.data
  const isOpen = a && ['open', 'acknowledged', 'in_progress'].includes(a.status)

  async function act(action: string, extra: Record<string, unknown> = {}) {
    setBusy(action)
    try {
      await api(`/alerts/${id}/actions`, { method: 'POST', body: { action, comment: comment || null, ...extra } })
      setComment('')
      qc.invalidateQueries({ queryKey: ['alerts'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      if (action === 'resolve' || action === 'dismiss') toast.success(action === 'resolve' ? 'Alerta resuelta.' : 'Alerta descartada.')
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'No se pudo completar la acción.')
    } finally {
      setBusy('')
    }
  }

  return (
    <Dialog open={id !== null} onOpenChange={(o) => !o && onClose()} title={a ? `Alerta #${a.number}: ${ALERT_TYPE[a.type]}` : 'Alerta'} className="w-[min(44rem,calc(100vw-2rem))]">
      {!a ? (
        <div className="h-40 animate-pulse rounded-panel bg-surface-2" />
      ) : (
        <div className="flex flex-col gap-5">
          <div className="flex flex-wrap gap-2">
            <Badge tone={PRIORITY_TONE[a.priority]}>Prioridad {PRIORITY[a.priority].toLowerCase()}</Badge>
            <Badge tone={isOpen ? 'accent' : 'neutral'}>{ALERT_STATUS[a.status]}</Badge>
          </div>
          <p className="text-sm">{a.description}</p>
          <div className={cn('grid gap-5', a.evidence_id && 'sm:grid-cols-[200px_1fr]')}>
            {a.evidence_id && can('recognition.view') && <SecureImage src={`/api/evidence/${a.evidence_id}`} alt="Evidencia" className="aspect-square w-full rounded-panel" />}
            <dl className="grid grid-cols-2 content-start gap-x-6 gap-y-3 text-sm">
              <div><dt className="text-muted">Fecha</dt><dd className="tabular font-medium">{formatDateTime(a.created_at)}</dd></div>
              <div><dt className="text-muted">Punto de acceso</dt><dd className="font-medium">{a.access_point_name ?? '—'}</dd></div>
              <div><dt className="text-muted">Cámara</dt><dd className="font-medium">{a.camera_name ?? '—'}</dd></div>
              <div>
                <dt className="text-muted">Persona</dt>
                <dd className="font-medium">{a.person_id ? <Link to={`/personas/${a.person_id}`} className="hover:text-accent">{a.person_name}</Link> : '—'}</dd>
              </div>
              <div><dt className="text-muted">Responsable</dt><dd className="font-medium">{a.assigned_name ?? 'Sin asignar'}</dd></div>
              {a.resolved_at && <div><dt className="text-muted">Cerrada</dt><dd className="tabular font-medium">{formatDateTime(a.resolved_at)}</dd></div>}
            </dl>
          </div>

          {can('alerts.manage') && (
            <div className="flex flex-col gap-3 border-t border-line pt-4">
              {isOpen && people.data && (
                <SelectField label="Responsable" value={a.assigned_to ?? ''} onChange={(e) => act('assign', { assigned_to: e.target.value || null })}>
                  <option value="">Sin asignar</option>
                  {people.data.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </SelectField>
              )}
              <label className="text-sm font-medium" htmlFor="alert-comment">Comentario</label>
              <textarea id="alert-comment" rows={2} value={comment} onChange={(e) => setComment(e.target.value)} className={cn(inputClass, 'h-auto py-2')} placeholder="Qué se hizo o se observó" />
              <div className="flex flex-wrap justify-end gap-2">
                <Button variant="ghost" disabled={!comment.trim()} loading={busy === 'comment'} onClick={() => act('comment')}>Comentar</Button>
                {a.status === 'open' && <Button variant="secondary" loading={busy === 'acknowledge'} onClick={() => act('acknowledge')}>Reconocer</Button>}
                {isOpen && a.status !== 'in_progress' && <Button variant="secondary" loading={busy === 'start'} onClick={() => act('start')}>Atender</Button>}
                {isOpen && <Button variant="secondary" disabled={!comment.trim()} loading={busy === 'dismiss'} onClick={() => act('dismiss')}>Descartar</Button>}
                {isOpen && <Button disabled={!comment.trim()} loading={busy === 'resolve'} onClick={() => act('resolve')}>Resolver</Button>}
                {!isOpen && <Button variant="secondary" loading={busy === 'reopen'} onClick={() => act('reopen')}>Reabrir</Button>}
              </div>
              {isOpen && !comment.trim() && <p className="text-right text-xs text-muted">Para resolver o descartar, escribe un comentario.</p>}
            </div>
          )}

          <div className="border-t border-line pt-4">
            <h3 className="text-sm font-semibold">Historial</h3>
            {a.actions?.length === 0 && <p className="mt-2 text-sm text-muted">Sin acciones todavía.</p>}
            <ol className="mt-2 space-y-2">
              {a.actions?.map((x, i) => (
                <li key={i} className="text-sm">
                  <span className="tabular text-muted">{formatDateTime(x.created_at)}</span>{' '}
                  <span className="font-medium">{x.actor_label}</span> {ACTION_LABEL[x.action]?.toLowerCase() ?? x.action}
                  {x.comment && <span className="text-muted">: {x.comment}</span>}
                </li>
              ))}
            </ol>
          </div>
        </div>
      )}
    </Dialog>
  )
}
