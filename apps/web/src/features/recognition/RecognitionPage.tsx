import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { DataTable, FilterSelect, PageHeader, Pager, PersonPicker, SecureImage, Segmented } from '@/components/common'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Dialog } from '@/components/ui/Dialog'
import { useCan } from '@/features/auth/session'
import { api } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import { DIRECTION, ID_RESULT, PERSON_STATUS } from '@/lib/labels'
import { useLiveInvalidation } from '@/lib/live'
import type { Page } from '@/lib/types'
import type { RecognitionEvent } from '@/lib/types2'

const RESULT_TONE: Record<string, 'ok' | 'danger' | 'accent' | 'neutral'> = { identified: 'ok', unknown: 'danger', uncertain: 'accent', technical_error: 'neutral' }

export function RecognitionPage() {
  useLiveInvalidation()
  const can = useCan()
  const [view, setView] = useState<'review' | 'all'>(can('recognition.review') ? 'review' : 'all')
  const [result, setResult] = useState('')
  const [page, setPage] = useState(1)
  const [reviewing, setReviewing] = useState<RecognitionEvent | null>(null)
  useEffect(() => setPage(1), [view, result])
  const list = useQuery({
    queryKey: ['recognition', { view, result, page }],
    queryFn: () => api<Page<RecognitionEvent>>('/recognition-events', { params: { review: view === 'review' ? 'pending' : undefined, result, page, page_size: 24 } }),
    placeholderData: keepPreviousData,
  })
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Reconocimiento facial"
        description="Cada evento resume un seguimiento completo: VISION compara varios fotogramas antes de decidir. Identificar a alguien no equivale a autorizar su ingreso."
      />
      <Segmented label="Vista" value={view} onChange={setView} options={can('recognition.review') ? [['review', 'Pendientes de revisión'], ['all', 'Todos los eventos']] : [['all', 'Todos los eventos']]} />
      {view === 'all' && (
        <div className="mt-4 flex gap-3">
          <FilterSelect label="Resultado" value={result} onChange={setResult}>
            <option value="">Todos los resultados</option>
            {Object.entries(ID_RESULT).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </FilterSelect>
        </div>
      )}
      <div className="mt-4">
        {view === 'review' ? (
          <>
            {list.data?.items.length === 0 && <p className="rounded-panel border border-dashed border-line-strong px-5 py-14 text-center text-sm text-muted">No hay coincidencias dudosas por revisar.</p>}
            <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {list.data?.items.map((e) => (
                <li key={e.id} className="overflow-hidden rounded-panel border border-line bg-surface">
                  {e.evidence_id ? <SecureImage src={`/api/evidence/${e.evidence_id}`} alt="Rostro detectado" className="aspect-[4/3] w-full" /> : <div className="grid aspect-[4/3] place-items-center bg-surface-2 text-sm text-muted">Sin imagen</div>}
                  <div className="space-y-1 px-4 py-3 text-sm">
                    <p className="font-medium">{e.candidate_name ? `¿${e.candidate_name}?` : 'Sin candidato claro'}</p>
                    <p className="text-muted">
                      {e.direction ? DIRECTION[e.direction] : 'Detección'} en {e.access_point_name ?? e.camera_name}, {formatDateTime(e.last_seen_at)}
                    </p>
                    {e.similarity !== null && <p className="tabular text-xs text-muted">Similitud media {e.similarity.toFixed(2)} en {e.frames} fotogramas</p>}
                  </div>
                  <div className="border-t border-line px-4 py-2.5 text-right">
                    <Button size="sm" onClick={() => setReviewing(e)}>Revisar</Button>
                  </div>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <DataTable
            minWidth={820}
            head={<><th>Fecha</th><th>Resultado</th><th>Persona</th><th>Cámara</th><th>Cruce</th><th>Similitud</th></>}
            loading={list.isPending}
            error={list.error}
            fetching={list.isFetching}
            empty={list.data?.items.length === 0 ? { title: 'Todavía no hay eventos de reconocimiento', hint: 'Aparecen cuando una cámara activa detecta rostros.' } : null}
          >
            {list.data?.items.map((e) => (
              <tr key={e.id}>
                <td className="tabular whitespace-nowrap px-4 py-2.5">{formatDateTime(e.last_seen_at)}</td>
                <td className="px-4 py-2.5"><Badge tone={RESULT_TONE[e.result]}>{ID_RESULT[e.result]}</Badge></td>
                <td className="px-4 py-2.5">
                  {e.candidate_name ?? '—'}
                  {e.person_status_at_event && e.person_status_at_event !== 'active' && <span className="block text-xs text-danger">{PERSON_STATUS[e.person_status_at_event]}</span>}
                </td>
                <td className="px-4 py-2.5 text-muted">{e.camera_name ?? '—'}</td>
                <td className="px-4 py-2.5 text-muted">{e.crossed_line && e.direction ? DIRECTION[e.direction] : 'No cruzó'}</td>
                <td className="tabular px-4 py-2.5 text-muted">{e.similarity !== null ? e.similarity.toFixed(2) : '—'}</td>
              </tr>
            ))}
          </DataTable>
        )}
        {list.data && <Pager page={page} pageSize={24} total={list.data.total} onPage={setPage} />}
      </div>
      <ReviewDialog event={reviewing} onClose={() => setReviewing(null)} />
    </div>
  )
}

function ReviewDialog({ event, onClose }: { event: RecognitionEvent | null; onClose: () => void }) {
  const qc = useQueryClient()
  const [person, setPerson] = useState<{ id: string; name: string } | null>(null)
  const [busy, setBusy] = useState('')
  useEffect(() => setPerson(event?.candidate_person_id ? { id: event.candidate_person_id, name: event.candidate_name ?? '' } : null), [event])
  async function decide(decision: 'confirm' | 'reject') {
    setBusy(decision)
    try {
      await api(`/recognition-events/${event!.id}/review`, { method: 'POST', body: { decision, person_id: decision === 'confirm' ? person?.id : null } })
      toast.success(decision === 'confirm' ? 'Identidad confirmada. El movimiento se actualizó.' : 'Coincidencia rechazada: se registra como desconocida.')
      ;['recognition', 'movements', 'alerts', 'dashboard'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))
      onClose()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'No se pudo guardar la revisión.')
    } finally {
      setBusy('')
    }
  }
  return (
    <Dialog open={event !== null} onOpenChange={(o) => !o && onClose()} title="Revisar coincidencia" description="Compara el rostro con la persona propuesta. Si confirmas, el movimiento se asocia a ella y se evalúa su autorización.">
      {event && (
        <div className="flex flex-col gap-4">
          <div className="grid grid-cols-2 gap-3">
            {event.evidence_id ? <SecureImage src={`/api/evidence/${event.evidence_id}`} alt="Rostro detectado" className="aspect-square w-full rounded-panel" /> : <div className="aspect-square rounded-panel bg-surface-2" />}
            <PersonPhoto personId={person?.id ?? null} />
          </div>
          <PersonPicker label="Persona" value={person} onChange={setPerson} />
          <div className="flex justify-end gap-2">
            <Button variant="secondary" loading={busy === 'reject'} onClick={() => decide('reject')}>No es esta persona</Button>
            <Button disabled={!person} loading={busy === 'confirm'} onClick={() => decide('confirm')}>Confirmar identidad</Button>
          </div>
        </div>
      )}
    </Dialog>
  )
}

function PersonPhoto({ personId }: { personId: string | null }) {
  const q = useQuery({ queryKey: ['persons', personId], queryFn: () => api<{ primary_photo_id: string | null }>(`/persons/${personId}`), enabled: Boolean(personId) })
  if (!personId || !q.data?.primary_photo_id) return <div className="grid aspect-square place-items-center rounded-panel bg-surface-2 text-xs text-muted">Foto de referencia</div>
  return <SecureImage src={`/api/persons/${personId}/photos/${q.data.primary_photo_id}`} alt="Foto de referencia" className="aspect-square w-full rounded-panel" />
}
