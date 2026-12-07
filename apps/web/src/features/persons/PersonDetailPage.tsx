import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Camera, Eye, Star, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'
import { DataTable, Pager, Panel, SecureImage, Segmented } from '@/components/common'
import { PhotoCapture, uploadPhoto } from '@/components/PhotoCapture'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Dialog } from '@/components/ui/Dialog'
import { SelectField, TextField } from '@/components/ui/Field'
import { ConfirmDialog } from '@/features/users/dialogs'
import { useCan } from '@/features/auth/session'
import { api } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import { AUTH_RESULT, CATEGORY_TONE, DIRECTION, DOC_TYPE, ID_RESULT } from '@/lib/labels'
import type { Page } from '@/lib/types'
import type { Group, Movement, Person, Photo } from '@/lib/types2'
import { PersonFormDialog, StatusBadge } from './PersonsPage'

type Tab = 'ficha' | 'fotos' | 'movimientos' | 'residencia'

export function PersonDetailPage() {
  const { id = '' } = useParams()
  const can = useCan()
  const [tab, setTab] = useState<Tab>('ficha')
  const q = useQuery({ queryKey: ['persons', id], queryFn: () => api<Person>(`/persons/${id}`) })
  if (q.isPending) return <div className="h-40 animate-pulse rounded-panel bg-surface-2" />
  if (q.isError) return <p className="text-danger">{q.error.message}</p>
  const p = q.data
  const tabs: [Tab, string][] = [['ficha', 'Ficha']]
  tabs.push(['fotos', `Fotografías y referencias (${p.face_references})`])
  if (can('movements.view')) tabs.push(['movimientos', 'Movimientos'])
  if (p.category.requires_unit && can('residents.view')) tabs.push(['residencia', 'Residencia'])

  return (
    <div className="mx-auto max-w-5xl">
      <Link to="/personas" className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-text">
        <ArrowLeft className="size-4" />
        Personas
      </Link>
      <div className="mt-4 flex flex-wrap items-center gap-4">
        {p.primary_photo_id ? (
          <SecureImage src={`/api/persons/${p.id}/photos/${p.primary_photo_id}`} alt={`Foto de ${p.full_name}`} className="size-16 rounded-full" />
        ) : (
          <div className="grid size-16 place-items-center rounded-full bg-surface-2 text-lg font-medium text-muted">
            {p.first_names[0]}
            {p.last_names[0]}
          </div>
        )}
        <div className="min-w-0 flex-1">
          <h1 className="text-2xl font-semibold">{p.full_name}</h1>
          <div className="mt-1.5 flex flex-wrap items-center gap-2 text-sm text-muted">
            <Badge tone={CATEGORY_TONE[p.category.code] ?? 'neutral'}>{p.category.name}</Badge>
            <StatusBadge status={p.status} />
            {p.inside !== null && <span>{p.inside ? 'Dentro de la institución' : 'Fuera de la institución'}</span>}
          </div>
        </div>
      </div>
      <div className="mt-6">
        <Segmented label="Secciones de la ficha" value={tab} onChange={setTab} options={tabs} />
      </div>
      <div className="mt-6">
        {tab === 'ficha' && <InfoTab p={p} />}
        {tab === 'fotos' && <PhotosTab p={p} />}
        {tab === 'movimientos' && <PersonMovements personId={p.id} />}
        {tab === 'residencia' && <ResidenceTab p={p} />}
      </div>
    </div>
  )
}

function InfoTab({ p }: { p: Person }) {
  const can = useCan()
  const qc = useQueryClient()
  const [edit, setEdit] = useState(false)
  const [doc, setDoc] = useState<string | null>(null)
  const [statusOpen, setStatusOpen] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const navigate = useNavigate()
  const refresh = () => qc.invalidateQueries({ queryKey: ['persons'] })
  return (
    <Panel
      title="Datos de la persona"
      actions={
        <div className="flex gap-2">
          {can('persons.delete') && (
            <Button variant="ghost" size="sm" className="text-danger" onClick={() => setDeleting(true)}>
              <Trash2 className="size-4" />
              Eliminar
            </Button>
          )}
          {can('persons.deactivate') && (
            <Button variant="secondary" size="sm" onClick={() => setStatusOpen(true)}>
              Cambiar estado
            </Button>
          )}
          {can('persons.edit') && (
            <Button size="sm" onClick={() => setEdit(true)}>
              Editar
            </Button>
          )}
        </div>
      }
    >
      <dl className="grid gap-x-8 gap-y-4 p-5 text-sm sm:grid-cols-2">
        <Item label="Nombres" value={p.first_names} />
        <Item label="Apellidos" value={p.last_names} />
        <Item label="Código institucional" value={p.institutional_code ?? '—'} />
        <div>
          <dt className="text-muted">{DOC_TYPE[p.document_type]}</dt>
          <dd className="mt-0.5 flex items-center gap-2 font-medium">
            <span className="tabular">{doc ?? p.document_masked}</span>
            {can('persons.view_sensitive') && !doc && (
              <button
                className="inline-flex items-center gap-1 text-xs font-normal text-accent hover:underline"
                onClick={async () => setDoc((await api<{ document_number: string }>(`/persons/${p.id}/document`)).document_number)}
              >
                <Eye className="size-3.5" />
                Mostrar (queda registrado)
              </button>
            )}
          </dd>
        </div>
        <Item label="Unidad y grupo" value={p.group ? `${p.group.unit_name}, ${p.group.name} (${p.group.academic_year}.º año)` : '—'} />
        <Item label="Fecha de registro" value={formatDateTime(p.created_at)} />
        {p.status !== 'active' && <Item label="Motivo del estado" value={p.status_reason ?? '—'} />}
        <Item label="Observaciones" value={p.notes ?? '—'} />
      </dl>
      <PersonFormDialog open={edit} onOpenChange={setEdit} person={p} onSaved={() => { refresh(); toast.success('Ficha actualizada.') }} />
      <StatusDialog open={statusOpen} onOpenChange={setStatusOpen} p={p} onDone={refresh} />
      <ConfirmDialog
        open={deleting}
        onOpenChange={setDeleting}
        title={`Eliminar a ${p.full_name}`}
        description="Se borran de forma definitiva la ficha, sus fotografías y sus referencias faciales: VISION dejará de reconocerla. Sus movimientos y alertas anteriores se conservan sin nombre, y la auditoría registra la eliminación. No se puede deshacer."
        confirmLabel="Eliminar definitivamente"
        danger
        onConfirm={async () => {
          await api(`/persons/${p.id}`, { method: 'DELETE' })
          qc.removeQueries({ queryKey: ['persons', p.id] })
          await refresh()
          toast.success(`${p.full_name} fue eliminada.`)
          navigate('/personas', { replace: true })
        }}
      />
    </Panel>
  )
}

function StatusDialog({ open, onOpenChange, p, onDone }: { open: boolean; onOpenChange: (o: boolean) => void; p: Person; onDone: () => void }) {
  const [status, setStatus] = useState(p.status)
  const [reason, setReason] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Cambiar estado" description="Una persona inactiva o suspendida puede ser identificada, pero su ingreso se deniega y genera una alerta.">
      <div className="flex flex-col gap-4">
        <SelectField label="Estado" value={status} onChange={(e) => setStatus(e.target.value as Person['status'])}>
          <option value="active">Activa</option>
          <option value="inactive">Inactiva</option>
          <option value="suspended">Suspendida</option>
        </SelectField>
        {status !== 'active' && <TextField label="Motivo" value={reason} onChange={(e) => setReason(e.target.value)} error={error} />}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            Cancelar
          </Button>
          <Button
            loading={busy}
            onClick={async () => {
              if (status !== 'active' && reason.trim().length < 3) return setError('Indica el motivo del cambio.')
              setBusy(true)
              try {
                await api(`/persons/${p.id}/status`, { method: 'POST', body: { status, reason } })
                toast.success('Estado actualizado.')
                onDone()
                onOpenChange(false)
              } catch (e) {
                setError(e instanceof Error ? e.message : 'No se pudo cambiar el estado.')
              } finally {
                setBusy(false)
              }
            }}
          >
            Guardar estado
          </Button>
        </div>
      </div>
    </Dialog>
  )
}

function PhotosTab({ p }: { p: Person }) {
  const can = useCan()
  const qc = useQueryClient()
  const [capture, setCapture] = useState(false)
  const [remove, setRemove] = useState<Photo | null>(null)
  const photos = useQuery({ queryKey: ['persons', p.id, 'photos'], queryFn: () => api<Photo[]>(`/persons/${p.id}/photos`) })
  const refresh = () => qc.invalidateQueries({ queryKey: ['persons'] })
  const manage = can('persons.manage_faces')
  return (
    <Panel
      title="Fotografías y referencias faciales"
      actions={
        manage && (
          <Button size="sm" onClick={() => setCapture(true)}>
            <Camera className="size-4" />
            Añadir fotografía
          </Button>
        )
      }
    >
      <p className="border-b border-line px-5 py-3 text-sm text-muted">
        Cada fotografía válida genera una referencia facial. Dos o tres fotos con distinta luz o ángulo mejoran el reconocimiento.
      </p>
      {photos.data?.length === 0 && <p className="px-5 py-10 text-center text-sm text-muted">Sin fotografías. Sin referencias, VISION no puede identificar a esta persona.</p>}
      <ul className="grid gap-4 p-5 sm:grid-cols-3 lg:grid-cols-4">
        {photos.data?.map((ph) => (
          <li key={ph.id} className="overflow-hidden rounded-panel border border-line">
            <SecureImage src={`/api/persons/${p.id}/photos/${ph.id}`} alt="Fotografía de referencia" className="aspect-square w-full" />
            <div className="flex items-center justify-between gap-2 px-3 py-2 text-xs">
              <span className="text-muted">
                {ph.id === p.primary_photo_id ? "Principal" : formatDateTime(ph.created_at)}
                {ph.quality !== null && `, calidad ${ph.quality.toFixed(2)}`}
              </span>
              {manage && (
                <span className="flex">
                  {ph.id !== p.primary_photo_id && (
                    <Button variant="ghost" size="icon" aria-label="Usar como principal" title="Usar como principal"
                      onClick={async () => { await api(`/persons/${p.id}/photos/${ph.id}/primary`, { method: 'POST' }); refresh() }}>
                      <Star className="size-4" />
                    </Button>
                  )}
                  <Button variant="ghost" size="icon" aria-label="Eliminar fotografía" onClick={() => setRemove(ph)}>
                    <Trash2 className="size-4" />
                  </Button>
                </span>
              )}
            </div>
          </li>
        ))}
      </ul>
      <PhotoCapture
        open={capture}
        onOpenChange={setCapture}
        onSubmit={async (blob) => {
          await uploadPhoto(`/persons/${p.id}/photos`, blob)
          toast.success('Referencia facial registrada.')
          refresh()
        }}
        onCamera={async (cameraId) => {
          await api(`/persons/${p.id}/photos/from-camera/${cameraId}`, { method: 'POST' })
          toast.success('Referencia facial registrada desde la cámara.')
          refresh()
        }}
      />
      {remove && (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setRemove(null)}
          title="Eliminar fotografía"
          description="Se elimina la fotografía y su referencia facial. El archivo se borra del servidor."
          confirmLabel="Eliminar"
          danger
          onConfirm={async () => {
            await api(`/persons/${p.id}/photos/${remove.id}`, { method: 'DELETE' })
            refresh()
          }}
        />
      )}
    </Panel>
  )
}

export function PersonMovements({ personId }: { personId: string }) {
  const [page, setPage] = useState(1)
  const q = useQuery({
    queryKey: ['movements', { personId, page }],
    queryFn: () => api<Page<Movement>>('/movements', { params: { person_id: personId, page, page_size: 15 } }),
  })
  return (
    <>
      <DataTable
        minWidth={640}
        head={<><th>Fecha y hora</th><th>Tipo</th><th>Punto de acceso</th><th>Identificación</th><th>Autorización</th></>}
        loading={q.isPending}
        error={q.error}
        empty={q.data?.items.length === 0 ? { title: 'Sin movimientos en los últimos tres meses' } : null}
      >
        {q.data?.items.map((m) => (
          <tr key={m.id}>
            <td className="tabular px-4 py-2.5">{formatDateTime(m.occurred_at)}</td>
            <td className="px-4 py-2.5">{DIRECTION[m.direction]}</td>
            <td className="px-4 py-2.5">{m.access_point_name}</td>
            <td className="px-4 py-2.5 text-muted">{m.source === 'manual' ? 'Registro manual' : ID_RESULT[m.identification_result]}</td>
            <td className="px-4 py-2.5">{AUTH_RESULT[m.authorization_result]}</td>
          </tr>
        ))}
      </DataTable>
      {q.data && <Pager page={page} pageSize={15} total={q.data.total} onPage={setPage} />}
    </>
  )
}

function ResidenceTab({ p }: { p: Person }) {
  const can = useCan()
  const qc = useQueryClient()
  const groups = useQuery({ queryKey: ['groups'], queryFn: () => api<Group[]>('/groups') })
  const history = useQuery({
    queryKey: ['persons', p.id, 'assignments'],
    queryFn: () => api<{ group: Person['group']; valid_from: string; valid_to: string | null }[]>(`/persons/${p.id}/assignments`),
  })
  const [groupId, setGroupId] = useState('')
  const [busy, setBusy] = useState(false)
  const refresh = () => qc.invalidateQueries({ queryKey: ['persons'] })
  return (
    <div className="flex flex-col gap-6">
      {can('residents.manage') && (
        <Panel title="Asignación actual">
          <div className="flex flex-wrap items-end gap-3 p-5">
            <SelectField label="Grupo" value={groupId || p.group?.id || ''} onChange={(e) => setGroupId(e.target.value)} className="min-w-72 flex-1">
              <option value="">Sin asignar</option>
              {groups.data?.filter((g) => g.is_active).map((g) => (
                <option key={g.id} value={g.id}>
                  {g.unit_name}, {g.name} ({g.academic_year}.º año)
                </option>
              ))}
            </SelectField>
            <Button
              loading={busy}
              disabled={!groupId || groupId === p.group?.id}
              onClick={async () => {
                setBusy(true)
                try {
                  await api(`/persons/${p.id}/assignment`, { method: 'PUT', body: { group_id: groupId } })
                  toast.success('Asignación actualizada.')
                  setGroupId('')
                  refresh()
                } catch (e) {
                  toast.error(e instanceof Error ? e.message : 'No se pudo asignar.')
                } finally {
                  setBusy(false)
                }
              }}
            >
              Asignar
            </Button>
            {p.group && (
              <Button variant="ghost" onClick={async () => { await api(`/persons/${p.id}/assignment`, { method: 'DELETE' }); refresh() }}>
                Quitar asignación
              </Button>
            )}
          </div>
        </Panel>
      )}
      <Panel title="Historial de asignaciones">
        {history.data?.length === 0 && <p className="px-5 py-8 text-center text-sm text-muted">Sin asignaciones registradas.</p>}
        <ul className="divide-y divide-line">
          {history.data?.map((a, i) => (
            <li key={i} className="flex flex-wrap justify-between gap-2 px-5 py-3 text-sm">
              <span className="font-medium">
                {a.group?.unit_name}, {a.group?.name} ({a.group?.academic_year}.º año)
              </span>
              <span className="tabular text-muted">
                Desde {a.valid_from}
                {a.valid_to ? ` hasta ${a.valid_to}` : ', vigente'}
              </span>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  )
}

function Item({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-muted">{label}</dt>
      <dd className="mt-0.5 break-words font-medium">{value}</dd>
    </div>
  )
}
