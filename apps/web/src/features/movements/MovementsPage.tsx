import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, Plus } from 'lucide-react'
import { useDeferredValue, useEffect, useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { DataTable, FilterSelect, PageHeader, Pager, PersonPicker, SearchInput, SecureImage } from '@/components/common'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Dialog } from '@/components/ui/Dialog'
import { SelectField, TextField } from '@/components/ui/Field'
import { useCan } from '@/features/auth/session'
import { api, ApiError } from '@/lib/api'
import { downloadFile } from '@/lib/download'
import { formatDateTime } from '@/lib/format'
import { AUTH_RESULT, DIRECTION, ID_RESULT } from '@/lib/labels'
import { useLiveInvalidation } from '@/lib/live'
import type { Page } from '@/lib/types'
import type { Movement } from '@/lib/types2'
import { useCategories } from '../persons/PersonsPage'

export function useAccessPointOptions() {
  return useQuery({
    queryKey: ['access-point-options'],
    queryFn: () => api<{ id: string; name: string; is_active: boolean }[]>('/access-points/options'),
    staleTime: 60_000,
  })
}

const today = () => new Date().toLocaleDateString('sv-SE', { timeZone: 'America/La_Paz' })

export function MovementsPage() {
  useLiveInvalidation()
  const can = useCan()
  const cats = useCategories()
  const points = useAccessPointOptions()
  const [q, setQ] = useState('')
  const query = useDeferredValue(q.trim())
  const [f, setF] = useState({ direction: '', category: '', access_point_id: '', authorization: '', start: '', end: '' })
  const [page, setPage] = useState(1)
  const [manual, setManual] = useState(false)
  const [evidence, setEvidence] = useState<Movement | null>(null)
  const [exporting, setExporting] = useState(false)
  useEffect(() => setPage(1), [query, f])
  const set = (k: keyof typeof f) => (v: string) => setF((s) => ({ ...s, [k]: v }))

  const list = useQuery({
    queryKey: ['movements', { query, f, page }],
    queryFn: () => api<Page<Movement>>('/movements', { params: { q: query, ...f, page, page_size: 25 } }),
    placeholderData: keepPreviousData,
  })
  const filtered = Boolean(query || Object.values(f).some(Boolean))

  async function exportCsv(fmt: string) {
    setExporting(true)
    try {
      const name = await downloadFile('/reports/movements', { fmt, period: 'custom', start: f.start || today(), end: f.end || today() })
      toast.success(`Descargado ${name}`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'No se pudo exportar.')
    } finally {
      setExporting(false)
    }
  }

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Movimientos"
        description="Entradas y salidas de los últimos tres meses. Cada registro vence individualmente tres meses después de su creación."
        actions={
          <>
            {can('movements.export') && (
              <Button variant="secondary" loading={exporting} onClick={() => exportCsv('xlsx')}>
                <Download className="size-4" />
                Exportar a Excel
              </Button>
            )}
            {can('movements.manual') && (
              <Button onClick={() => setManual(true)}>
                <Plus className="size-4" />
                Registro manual
              </Button>
            )}
          </>
        }
      />
      <div className="flex flex-wrap items-end gap-3">
        <SearchInput value={q} onChange={setQ} placeholder="Buscar por nombre o código" />
        <FilterSelect label="Tipo" value={f.direction} onChange={set('direction')}>
          <option value="">Entradas y salidas</option>
          <option value="in">Entradas</option>
          <option value="out">Salidas</option>
        </FilterSelect>
        <FilterSelect label="Categoría" value={f.category} onChange={set('category')}>
          <option value="">Todas las categorías</option>
          {cats.data?.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
        </FilterSelect>
        <FilterSelect label="Punto de acceso" value={f.access_point_id} onChange={set('access_point_id')}>
          <option value="">Todos los puntos</option>
          {points.data?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </FilterSelect>
        <FilterSelect label="Autorización" value={f.authorization} onChange={set('authorization')}>
          <option value="">Cualquier resultado</option>
          <option value="authorized">Autorizados</option>
          <option value="denied">Denegados</option>
          <option value="not_evaluated">Sin evaluar</option>
        </FilterSelect>
        <label className="flex items-center gap-2 text-sm text-muted">
          Desde
          <input type="date" value={f.start} max={f.end || undefined} onChange={(e) => set('start')(e.target.value)} className="h-10 rounded-control border border-line-strong bg-surface px-2 text-text" />
        </label>
        <label className="flex items-center gap-2 text-sm text-muted">
          Hasta
          <input type="date" value={f.end} min={f.start || undefined} onChange={(e) => set('end')(e.target.value)} className="h-10 rounded-control border border-line-strong bg-surface px-2 text-text" />
        </label>
      </div>
      <div className="mt-4">
        <DataTable
          minWidth={900}
          head={<><th>Fecha y hora</th><th>Tipo</th><th>Persona</th><th>Punto de acceso</th><th>Identificación</th><th>Autorización</th><th><span className="sr-only">Evidencia</span></th></>}
          loading={list.isPending}
          error={list.error}
          fetching={list.isFetching}
          empty={list.data?.items.length === 0 ? (filtered ? { title: 'Ningún movimiento coincide', hint: 'Cambia los filtros o el periodo.' } : { title: 'Todavía no hay movimientos', hint: 'Aparecerán cuando una persona cruce la línea de una cámara o se registre manualmente.' }) : null}
        >
          {list.data?.items.map((m) => (
            <tr key={m.id}>
              <td className="tabular whitespace-nowrap px-4 py-2.5">{formatDateTime(m.occurred_at)}</td>
              <td className="px-4 py-2.5"><Badge tone={m.direction === 'in' ? 'accent' : 'neutral'}>{DIRECTION[m.direction]}</Badge></td>
              <td className="max-w-56 px-4 py-2.5">
                {m.person_id ? (
                  <Link to={`/personas/${m.person_id}`} className="block truncate font-medium hover:text-accent">{m.person_name}</Link>
                ) : (
                  <span className="text-muted">Persona desconocida</span>
                )}
                {m.category && <span className="block text-xs text-muted">{m.category}</span>}
              </td>
              <td className="px-4 py-2.5">
                {m.access_point_name}
                <span className="block text-xs text-muted">{m.source === 'manual' ? 'Registro manual' : m.camera_name}</span>
              </td>
              <td className="px-4 py-2.5 text-muted">{ID_RESULT[m.identification_result]}</td>
              <td className="px-4 py-2.5">
                <Badge tone={m.authorization_result === 'denied' ? 'danger' : m.authorization_result === 'authorized' ? 'ok' : 'neutral'}>
                  {AUTH_RESULT[m.authorization_result]}
                </Badge>
                {m.authorization_reason && <span className="mt-0.5 block text-xs text-muted">{m.authorization_reason}</span>}
              </td>
              <td className="px-2 py-2 text-right">
                {m.evidence_id && can('recognition.view') && (
                  <Button variant="ghost" size="sm" onClick={() => setEvidence(m)}>Evidencia</Button>
                )}
              </td>
            </tr>
          ))}
        </DataTable>
        {list.data && <Pager page={page} pageSize={25} total={list.data.total} onPage={setPage} />}
      </div>
      <ManualMovementDialog open={manual} onOpenChange={setManual} />
      <Dialog open={evidence !== null} onOpenChange={(o) => !o && setEvidence(null)} title="Evidencia del movimiento"
        description={evidence ? `${evidence.person_name ?? 'Persona desconocida'}, ${formatDateTime(evidence.occurred_at)}. Vence el ${formatDateTime(evidence.expires_at)}.` : undefined}>
        {evidence?.evidence_id && <SecureImage src={`/api/evidence/${evidence.evidence_id}`} alt="Recorte del rostro" className="mx-auto max-h-96 rounded-panel object-contain" />}
      </Dialog>
    </div>
  )
}

function ManualMovementDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const qc = useQueryClient()
  const points = useAccessPointOptions()
  const [person, setPerson] = useState<{ id: string; name: string } | null>(null)
  const [direction, setDirection] = useState('in')
  const [point, setPoint] = useState('')
  const [note, setNote] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (open) { setPerson(null); setNote(''); setErrors({}); setDirection('in') }
  }, [open])
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Registro manual" description="Para cuando la cámara no pudo registrar el paso. Queda identificado como manual y en la auditoría.">
      <div className="flex flex-col gap-4">
        <PersonPicker label="Persona" value={person} onChange={setPerson} error={errors.person_id} />
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField label="Tipo" value={direction} onChange={(e) => setDirection(e.target.value)}>
            <option value="in">Entrada</option>
            <option value="out">Salida</option>
          </SelectField>
          <SelectField label="Punto de acceso" value={point} onChange={(e) => setPoint(e.target.value)} error={errors.access_point_id}>
            <option value="" disabled>Elegir</option>
            {points.data?.filter((p) => p.is_active).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </SelectField>
        </div>
        <TextField label="Motivo" value={note} onChange={(e) => setNote(e.target.value)} error={errors.note} placeholder="Ej.: cámara fuera de servicio" />
        {errors.form && <p role="alert" className="text-sm text-danger">{errors.form}</p>}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button
            loading={busy}
            onClick={async () => {
              const errs: Record<string, string> = {}
              if (!person) errs.person_id = 'Elige la persona.'
              if (!point) errs.access_point_id = 'Elige el punto de acceso.'
              if (note.trim().length < 3) errs.note = 'Indica el motivo.'
              setErrors(errs)
              if (Object.keys(errs).length) return
              setBusy(true)
              try {
                const m = await api<Movement>('/movements', { method: 'POST', body: { person_id: person!.id, direction, access_point_id: point, note } })
                toast.success(`${DIRECTION[m.direction]} registrada: ${AUTH_RESULT[m.authorization_result].toLowerCase()}.`)
                qc.invalidateQueries({ queryKey: ['movements'] })
                onOpenChange(false)
              } catch (e) {
                if (e instanceof ApiError && e.fieldErrors.length) setErrors(Object.fromEntries(e.fieldErrors.map((x) => [x.field ?? 'form', x.message])))
                else setErrors({ form: e instanceof Error ? e.message : 'No se pudo registrar.' })
              } finally {
                setBusy(false)
              }
            }}
          >
            Registrar
          </Button>
        </div>
      </div>
    </Dialog>
  )
}
