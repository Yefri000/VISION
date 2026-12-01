import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { Camera, Plus } from 'lucide-react'
import { useDeferredValue, useEffect, useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { DataTable, FilterSelect, PageHeader, Pager, PersonPicker, SearchInput, Segmented } from '@/components/common'
import { PhotoCapture, uploadPhoto } from '@/components/PhotoCapture'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Dialog } from '@/components/ui/Dialog'
import { SelectField, TextField } from '@/components/ui/Field'
import { useCan } from '@/features/auth/session'
import { api, ApiError } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import { DOC_TYPE, WEEKDAYS } from '@/lib/labels'
import type { Page } from '@/lib/types'
import type { Person, VisitAuthorization } from '@/lib/types2'
import { useAccessPointOptions } from '../movements/MovementsPage'

const STATE: Record<string, [string, 'ok' | 'neutral' | 'danger' | 'accent']> = {
  active: ['Vigente', 'ok'], scheduled: ['Programada', 'accent'], expired: ['Vencida', 'neutral'], revoked: ['Revocada', 'danger'],
}

export function VisitorsPage() {
  const can = useCan()
  const [tab, setTab] = useState<'auth' | 'visitors'>('auth')
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Visitantes" description="Un visitante solo puede ingresar con una autorización vigente para ese punto, día y horario." />
      <Segmented label="Sección" value={tab} onChange={setTab} options={[['auth', 'Autorizaciones'], ['visitors', 'Visitantes registrados']]} />
      <div className="mt-5">{tab === 'auth' ? <Authorizations canManage={can('visitors.manage')} canRevoke={can('visitors.revoke')} /> : <Visitors canManage={can('visitors.manage')} />}</div>
    </div>
  )
}

function Authorizations({ canManage, canRevoke }: { canManage: boolean; canRevoke: boolean }) {
  const qc = useQueryClient()
  const points = useAccessPointOptions()
  const [state, setState] = useState('active')
  const [page, setPage] = useState(1)
  const [form, setForm] = useState(false)
  const [revoke, setRevoke] = useState<VisitAuthorization | null>(null)
  useEffect(() => setPage(1), [state])
  const list = useQuery({
    queryKey: ['visit-authorizations', { state, page }],
    queryFn: () => api<Page<VisitAuthorization>>('/visit-authorizations', { params: { state, page, page_size: 20 } }),
    placeholderData: keepPreviousData,
  })
  const pointName = (id: string) => points.data?.find((p) => p.id === id)?.name ?? '—'
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <FilterSelect label="Estado" value={state} onChange={setState}>
          <option value="active">Vigentes</option>
          <option value="scheduled">Programadas</option>
          <option value="expired">Vencidas</option>
          <option value="revoked">Revocadas</option>
          <option value="">Todas</option>
        </FilterSelect>
        {canManage && <Button onClick={() => setForm(true)}><Plus className="size-4" />Nueva autorización</Button>}
      </div>
      <div className="mt-4">
        <DataTable
          minWidth={880}
          head={<><th>Visitante</th><th>Responsable y motivo</th><th>Vigencia</th><th>Horario</th><th>Puntos</th><th>Estado</th><th /></>}
          loading={list.isPending}
          error={list.error}
          fetching={list.isFetching}
          empty={list.data?.items.length === 0 ? { title: 'No hay autorizaciones en este estado' } : null}
        >
          {list.data?.items.map((a) => (
            <tr key={a.id}>
              <td className="px-4 py-2.5"><Link to={`/personas/${a.visitor_person_id}`} className="font-medium hover:text-accent">{a.visitor_name}</Link></td>
              <td className="max-w-64 px-4 py-2.5"><span className="block">{a.host_name ?? 'Sin responsable'}</span><span className="block truncate text-xs text-muted">{a.reason}</span></td>
              <td className="tabular whitespace-nowrap px-4 py-2.5 text-xs">{formatDateTime(a.valid_from)}<br />{formatDateTime(a.valid_until)}</td>
              <td className="px-4 py-2.5 text-xs text-muted">
                {a.daily_start ? `${a.daily_start.slice(0, 5)}–${a.daily_end?.slice(0, 5)}` : 'Todo el día'}
                <br />
                {a.weekdays?.length ? a.weekdays.map((d) => WEEKDAYS[d - 1]).join(', ') : 'Todos los días'}
              </td>
              <td className="px-4 py-2.5 text-xs text-muted">{a.access_point_ids.length ? a.access_point_ids.map(pointName).join(', ') : 'Todos'}</td>
              <td className="px-4 py-2.5"><Badge tone={STATE[a.status][1]}>{STATE[a.status][0]}</Badge></td>
              <td className="px-2 py-2 text-right">{canRevoke && (a.status === 'active' || a.status === 'scheduled') && <Button variant="ghost" size="sm" onClick={() => setRevoke(a)}>Revocar</Button>}</td>
            </tr>
          ))}
        </DataTable>
        {list.data && <Pager page={page} pageSize={20} total={list.data.total} onPage={setPage} />}
      </div>
      <AuthorizationDialog open={form} onOpenChange={setForm} onSaved={() => qc.invalidateQueries({ queryKey: ['visit-authorizations'] })} />
      <RevokeDialog value={revoke} onClose={() => setRevoke(null)} onDone={() => qc.invalidateQueries({ queryKey: ['visit-authorizations'] })} />
    </>
  )
}

const pad = (n: number) => String(n).padStart(2, '0')
function localInput(d: Date) {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function AuthorizationDialog({ open, onOpenChange, onSaved }: { open: boolean; onOpenChange: (o: boolean) => void; onSaved: () => void }) {
  const points = useAccessPointOptions()
  const [visitor, setVisitor] = useState<{ id: string; name: string } | null>(null)
  const [host, setHost] = useState<{ id: string; name: string } | null>(null)
  const [v, setV] = useState({ reason: '', from: '', until: '', start: '', end: '', weekdays: [] as number[], points: [] as string[] })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!open) return
    const now = new Date()
    setVisitor(null)
    setHost(null)
    setErrors({})
    setV({ reason: '', from: localInput(now), until: localInput(new Date(now.getTime() + 4 * 3600_000)), start: '', end: '', weekdays: [], points: [] })
  }, [open])
  const toggle = (k: 'weekdays' | 'points', x: never) => setV((s) => ({ ...s, [k]: (s[k] as never[]).includes(x) ? (s[k] as never[]).filter((y) => y !== x) : [...(s[k] as never[]), x] }))

  async function submit() {
    const errs: Record<string, string> = {}
    if (!visitor) errs.visitor_person_id = 'Elige el visitante.'
    if (v.reason.trim().length < 3) errs.reason = 'Indica el motivo de la visita.'
    if (!v.from || !v.until || new Date(v.until) <= new Date(v.from)) errs.until = 'La vigencia debe terminar después de empezar.'
    if (Boolean(v.start) !== Boolean(v.end)) errs.end = 'Indica hora de inicio y de fin, o ninguna.'
    setErrors(errs)
    if (Object.keys(errs).length) return
    setBusy(true)
    try {
      await api('/visit-authorizations', {
        method: 'POST',
        body: {
          visitor_person_id: visitor!.id, host_person_id: host?.id ?? null, reason: v.reason,
          valid_from: new Date(v.from).toISOString(), valid_until: new Date(v.until).toISOString(),
          daily_start: v.start || null, daily_end: v.end || null, weekdays: v.weekdays.length ? v.weekdays : null, access_point_ids: v.points,
        },
      })
      toast.success('Autorización registrada.')
      onSaved()
      onOpenChange(false)
    } catch (e) {
      if (e instanceof ApiError && e.fieldErrors.length) setErrors(Object.fromEntries(e.fieldErrors.map((x) => [x.field ?? 'form', x.message])))
      else setErrors({ form: e instanceof Error ? e.message : 'No se pudo registrar.' })
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Nueva autorización de visita" className="w-[min(42rem,calc(100vw-2rem))]">
      <div className="flex flex-col gap-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <PersonPicker label="Visitante" value={visitor} onChange={setVisitor} category="visitor" error={errors.visitor_person_id} />
          <PersonPicker label="Responsable (opcional)" value={host} onChange={setHost} excludeCategory="visitor" error={errors.host_person_id} />
        </div>
        <TextField label="Motivo de la visita" value={v.reason} onChange={(e) => setV({ ...v, reason: e.target.value })} error={errors.reason} />
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Desde" type="datetime-local" value={v.from} onChange={(e) => setV({ ...v, from: e.target.value })} />
          <TextField label="Hasta" type="datetime-local" value={v.until} onChange={(e) => setV({ ...v, until: e.target.value })} error={errors.until} />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Hora de inicio diaria" type="time" value={v.start} onChange={(e) => setV({ ...v, start: e.target.value })} hint="Opcional" />
          <TextField label="Hora de fin diaria" type="time" value={v.end} onChange={(e) => setV({ ...v, end: e.target.value })} error={errors.end} />
        </div>
        <fieldset>
          <legend className="text-sm font-medium">Días permitidos <span className="font-normal text-muted">(ninguno marcado: todos)</span></legend>
          <div className="mt-2 flex flex-wrap gap-2">
            {WEEKDAYS.map((d, i) => (
              <label key={d} className="flex items-center gap-1.5 rounded-control border border-line px-2.5 py-1.5 text-sm">
                <input type="checkbox" checked={v.weekdays.includes(i + 1)} onChange={() => toggle('weekdays', (i + 1) as never)} className="accent-[var(--accent)]" />
                {d}
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend className="text-sm font-medium">Puntos de acceso <span className="font-normal text-muted">(ninguno marcado: todos)</span></legend>
          <div className="mt-2 flex flex-wrap gap-2">
            {points.data?.filter((p) => p.is_active).map((p) => (
              <label key={p.id} className="flex items-center gap-1.5 rounded-control border border-line px-2.5 py-1.5 text-sm">
                <input type="checkbox" checked={v.points.includes(p.id)} onChange={() => toggle('points', p.id as never)} className="accent-[var(--accent)]" />
                {p.name}
              </label>
            ))}
          </div>
        </fieldset>
        {errors.form && <p role="alert" className="text-sm text-danger">{errors.form}</p>}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button loading={busy} onClick={submit}>Registrar autorización</Button>
        </div>
      </div>
    </Dialog>
  )
}

function RevokeDialog({ value, onClose, onDone }: { value: VisitAuthorization | null; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => { setReason(''); setError('') }, [value])
  return (
    <Dialog open={value !== null} onOpenChange={(o) => !o && onClose()} title="Revocar autorización" description={value ? `${value.visitor_name} ya no podrá ingresar con esta autorización.` : undefined}>
      <div className="flex flex-col gap-4">
        <TextField label="Motivo" value={reason} onChange={(e) => setReason(e.target.value)} error={error} autoFocus />
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancelar</Button>
          <Button variant="danger" loading={busy} onClick={async () => {
            if (reason.trim().length < 3) return setError('Indica el motivo.')
            setBusy(true)
            try {
              await api(`/visit-authorizations/${value!.id}/revoke`, { method: 'POST', body: { reason } })
              toast.success('Autorización revocada.')
              onDone()
              onClose()
            } catch (e) { setError(e instanceof Error ? e.message : 'No se pudo revocar.') } finally { setBusy(false) }
          }}>Revocar</Button>
        </div>
      </div>
    </Dialog>
  )
}

function Visitors({ canManage }: { canManage: boolean }) {
  const qc = useQueryClient()
  const [q, setQ] = useState('')
  const query = useDeferredValue(q.trim())
  const [page, setPage] = useState(1)
  const [form, setForm] = useState(false)
  const [photoFor, setPhotoFor] = useState<Person | null>(null)
  useEffect(() => setPage(1), [query])
  const list = useQuery({
    queryKey: ['persons', 'visitors', { query, page }],
    queryFn: () => api<Page<Person>>('/visitors', { params: { q: query, page, page_size: 20 } }),
    placeholderData: keepPreviousData,
  })
  return (
    <>
      <div className="flex flex-wrap items-end gap-3">
        <SearchInput value={q} onChange={setQ} placeholder="Buscar visitante por nombre o documento" />
        {canManage && <Button onClick={() => setForm(true)}><Plus className="size-4" />Registrar visitante</Button>}
      </div>
      <div className="mt-4">
        <DataTable
          minWidth={640}
          head={<><th>Visitante</th><th>Documento</th><th>Referencias faciales</th><th>Registrado</th><th /></>}
          loading={list.isPending}
          error={list.error}
          empty={list.data?.items.length === 0 ? { title: query ? 'Ningún visitante coincide' : 'Todavía no hay visitantes registrados' } : null}
        >
          {list.data?.items.map((p) => (
            <tr key={p.id}>
              <td className="px-4 py-2.5"><Link to={`/personas/${p.id}`} className="font-medium hover:text-accent">{p.full_name}</Link></td>
              <td className="px-4 py-2.5 text-muted">{DOC_TYPE[p.document_type]} {p.document_masked}</td>
              <td className="tabular px-4 py-2.5">{p.face_references || <span className="text-warn">Sin referencias</span>}</td>
              <td className="tabular px-4 py-2.5 text-muted">{formatDateTime(p.created_at)}</td>
              <td className="px-2 py-2 text-right">{canManage && <Button variant="ghost" size="sm" onClick={() => setPhotoFor(p)}><Camera className="size-4" />Foto</Button>}</td>
            </tr>
          ))}
        </DataTable>
        {list.data && <Pager page={page} pageSize={20} total={list.data.total} onPage={setPage} />}
      </div>
      <VisitorDialog open={form} onOpenChange={setForm} onSaved={(p) => { qc.invalidateQueries({ queryKey: ['persons'] }); setPhotoFor(p) }} />
      <PhotoCapture open={photoFor !== null} onOpenChange={(o) => !o && setPhotoFor(null)} onSubmit={async (blob) => {
        await uploadPhoto(`/visitors/${photoFor!.id}/photo`, blob)
        toast.success('Referencia facial registrada.')
        qc.invalidateQueries({ queryKey: ['persons'] })
      }} />
    </>
  )
}

function VisitorDialog({ open, onOpenChange, onSaved }: { open: boolean; onOpenChange: (o: boolean) => void; onSaved: (p: Person) => void }) {
  const [v, setV] = useState({ first_names: '', last_names: '', document_type: 'ci', document_number: '', notes: '' })
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  useEffect(() => { if (open) { setV({ first_names: '', last_names: '', document_type: 'ci', document_number: '', notes: '' }); setErrors({}) } }, [open])
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Registrar visitante" description="Después podrás tomarle una foto de referencia y crear su autorización.">
      <div className="flex flex-col gap-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Nombres" value={v.first_names} onChange={(e) => setV({ ...v, first_names: e.target.value })} error={errors.first_names} autoFocus />
          <TextField label="Apellidos" value={v.last_names} onChange={(e) => setV({ ...v, last_names: e.target.value })} error={errors.last_names} />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField label="Tipo de documento" value={v.document_type} onChange={(e) => setV({ ...v, document_type: e.target.value })}>
            {Object.entries(DOC_TYPE).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </SelectField>
          <TextField label="Número de documento" value={v.document_number} onChange={(e) => setV({ ...v, document_number: e.target.value })} error={errors.document_number} autoComplete="off" />
        </div>
        {errors.form && <p role="alert" className="text-sm text-danger">{errors.form}</p>}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button loading={busy} onClick={async () => {
            const errs: Record<string, string> = {}
            if (!v.first_names.trim()) errs.first_names = 'Escribe los nombres.'
            if (!v.last_names.trim()) errs.last_names = 'Escribe los apellidos.'
            if (v.document_number.trim().length < 3) errs.document_number = 'Escribe el número de documento.'
            setErrors(errs)
            if (Object.keys(errs).length) return
            setBusy(true)
            try {
              const p = await api<Person>('/visitors', { method: 'POST', body: v })
              toast.success(`${p.full_name} registrado.`)
              onOpenChange(false)
              onSaved(p)
            } catch (e) {
              if (e instanceof ApiError && e.fieldErrors.length) setErrors(Object.fromEntries(e.fieldErrors.map((x) => [x.field ?? 'form', x.message])))
              else setErrors({ form: e instanceof Error ? e.message : 'No se pudo registrar.' })
            } finally { setBusy(false) }
          }}>Registrar</Button>
        </div>
      </div>
    </Dialog>
  )
}
