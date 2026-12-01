import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { useDeferredValue, useEffect, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { toast } from 'sonner'
import { DataTable, FilterSelect, PageHeader, Pager, SearchInput, SecureImage } from '@/components/common'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Dialog } from '@/components/ui/Dialog'
import { SelectField, TextField } from '@/components/ui/Field'
import { useCan } from '@/features/auth/session'
import { api, ApiError } from '@/lib/api'
import { CATEGORY_TONE, DOC_TYPE, PERSON_STATUS } from '@/lib/labels'
import type { Page } from '@/lib/types'
import type { Category, Person } from '@/lib/types2'

export function useCategories() {
  return useQuery({ queryKey: ['person-categories'], queryFn: () => api<Category[]>('/person-categories'), staleTime: Infinity })
}

export function StatusBadge({ status }: { status: Person['status'] }) {
  return <Badge tone={status === 'active' ? 'ok' : status === 'suspended' ? 'danger' : 'neutral'}>{PERSON_STATUS[status]}</Badge>
}

export function PersonsPage() {
  const can = useCan()
  const navigate = useNavigate()
  const cats = useCategories()
  const [q, setQ] = useState('')
  const query = useDeferredValue(q.trim())
  const [category, setCategory] = useState('')
  const [status, setStatus] = useState('')
  const [inside, setInside] = useState('')
  const [page, setPage] = useState(1)
  const [formOpen, setFormOpen] = useState(false)
  useEffect(() => setPage(1), [query, category, status, inside])

  const list = useQuery({
    queryKey: ['persons', { query, category, status, inside, page }],
    queryFn: () => api<Page<Person>>('/persons', { params: { q: query, category, status, inside, page, page_size: 20 } }),
    placeholderData: keepPreviousData,
  })
  const filtered = Boolean(query || category || status || inside)

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Personas"
        description="Fichas permanentes de residentes, personal y visitantes. No se borran con la depuración de tres meses."
        actions={
          can('persons.create') && (
            <Button onClick={() => setFormOpen(true)}>
              <Plus className="size-4" />
              Nueva persona
            </Button>
          )
        }
      />
      <div className="flex flex-wrap items-end gap-3">
        <SearchInput value={q} onChange={setQ} placeholder="Buscar por nombre, código o número de documento" />
        <FilterSelect label="Categoría" value={category} onChange={setCategory}>
          <option value="">Todas las categorías</option>
          {cats.data?.map((c) => (
            <option key={c.code} value={c.code}>
              {c.name}
            </option>
          ))}
        </FilterSelect>
        <FilterSelect label="Estado" value={status} onChange={setStatus}>
          <option value="">Todos los estados</option>
          <option value="active">Activas</option>
          <option value="inactive">Inactivas</option>
          <option value="suspended">Suspendidas</option>
        </FilterSelect>
        <FilterSelect label="Presencia" value={inside} onChange={setInside}>
          <option value="">Dentro y fuera</option>
          <option value="true">Dentro</option>
          <option value="false">Fuera</option>
        </FilterSelect>
      </div>
      <div className="mt-4">
        <DataTable
          head={
            <>
              <th>Persona</th>
              <th>Categoría</th>
              <th>Unidad y grupo</th>
              <th>Referencias</th>
              <th>Estado</th>
              <th>Presencia</th>
            </>
          }
          loading={list.isPending}
          error={list.error}
          onRetry={() => list.refetch()}
          fetching={list.isFetching}
          empty={
            list.data?.items.length === 0
              ? filtered
                ? { title: 'Ninguna persona coincide', hint: 'Prueba con otro término o quita los filtros.' }
                : { title: 'Todavía no hay personas registradas', hint: can('persons.create') ? 'Registra la primera con Nueva persona.' : undefined }
              : null
          }
        >
          {list.data?.items.map((p) => (
            <tr key={p.id} className="cursor-pointer hover:bg-surface-2/60" onClick={() => navigate(`/personas/${p.id}`)}>
              <td className="px-4 py-2.5">
                <div className="flex items-center gap-3">
                  {p.primary_photo_id ? (
                    <SecureImage src={`/api/persons/${p.id}/photos/${p.primary_photo_id}`} alt="" className="size-9 shrink-0 rounded-full" />
                  ) : (
                    <div className="grid size-9 shrink-0 place-items-center rounded-full bg-surface-2 text-xs font-medium text-muted">
                      {p.first_names[0]}
                      {p.last_names[0]}
                    </div>
                  )}
                  <div className="min-w-0">
                    <Link to={`/personas/${p.id}`} onClick={(e) => e.stopPropagation()} className="block truncate font-medium hover:text-accent">
                      {p.last_names}, {p.first_names}
                    </Link>
                    <p className="truncate text-xs text-muted">{p.institutional_code ?? `${DOC_TYPE[p.document_type]} ${p.document_masked}`}</p>
                  </div>
                </div>
              </td>
              <td className="px-4 py-2.5">
                <Badge tone={CATEGORY_TONE[p.category.code] ?? 'neutral'}>{p.category.name}</Badge>
              </td>
              <td className="px-4 py-2.5 text-muted">{p.group ? `${p.group.unit_name}, ${p.group.name} (${p.group.academic_year}.º año)` : '—'}</td>
              <td className="tabular px-4 py-2.5">{p.face_references === 0 ? <span className="text-warn">Sin referencias</span> : p.face_references}</td>
              <td className="px-4 py-2.5">
                <StatusBadge status={p.status} />
              </td>
              <td className="px-4 py-2.5 text-muted">{p.inside === true ? 'Dentro' : p.inside === false ? 'Fuera' : 'Sin registro'}</td>
            </tr>
          ))}
        </DataTable>
        {list.data && <Pager page={page} pageSize={20} total={list.data.total} onPage={setPage} />}
      </div>
      <PersonFormDialog
        open={formOpen}
        onOpenChange={setFormOpen}
        person={null}
        onSaved={(p) => {
          toast.success(`${p.full_name} registrada.`)
          navigate(`/personas/${p.id}`)
        }}
      />
    </div>
  )
}

export function PersonFormDialog({
  open,
  onOpenChange,
  person,
  onSaved,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  person: Person | null
  onSaved: (p: Person) => void
}) {
  const cats = useCategories()
  const qc = useQueryClient()
  const blank = { first_names: '', last_names: '', institutional_code: '', document_type: 'ci', document_number: '', category_id: '', notes: '' }
  const [v, setV] = useState(blank)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)
  useEffect(() => {
    if (!open) return
    setErrors({})
    setV(
      person
        ? {
            first_names: person.first_names,
            last_names: person.last_names,
            institutional_code: person.institutional_code ?? '',
            document_type: person.document_type,
            document_number: '',
            category_id: person.category.id,
            notes: person.notes ?? '',
          }
        : blank,
    )
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, person])
  const set = (k: keyof typeof blank) => (e: { target: { value: string } }) => {
    setV((s) => ({ ...s, [k]: e.target.value }))
    setErrors((x) => ({ ...x, [k]: '' }))
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    const errs: Record<string, string> = {}
    if (!v.first_names.trim()) errs.first_names = 'Escribe los nombres.'
    if (!v.last_names.trim()) errs.last_names = 'Escribe los apellidos.'
    if (!person && v.document_number.trim().length < 3) errs.document_number = 'Escribe el número de documento.'
    if (!v.category_id) errs.category_id = 'Elige la categoría.'
    setErrors(errs)
    if (Object.keys(errs).length) return
    setSaving(true)
    try {
      const body: Record<string, unknown> = {
        first_names: v.first_names,
        last_names: v.last_names,
        institutional_code: v.institutional_code,
        document_type: v.document_type,
        category_id: v.category_id,
        notes: v.notes || null,
      }
      if (v.document_number.trim()) body.document_number = v.document_number
      const saved = person
        ? await api<Person>(`/persons/${person.id}`, { method: 'PATCH', body })
        : await api<Person>('/persons', { method: 'POST', body })
      qc.invalidateQueries({ queryKey: ['persons'] })
      onOpenChange(false)
      onSaved(saved)
    } catch (err) {
      if (err instanceof ApiError && err.fieldErrors.length) setErrors(Object.fromEntries(err.fieldErrors.map((f) => [f.field ?? 'form', f.message])))
      else setErrors({ form: err instanceof Error ? err.message : 'No se pudo guardar.' })
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={person ? 'Editar ficha' : 'Nueva persona'} description="Usa solo datos autorizados por la institución.">
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Nombres" value={v.first_names} onChange={set('first_names')} error={errors.first_names} autoFocus />
          <TextField label="Apellidos" value={v.last_names} onChange={set('last_names')} error={errors.last_names} />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField label="Categoría" value={v.category_id} onChange={set('category_id')} error={errors.category_id}>
            <option value="" disabled>
              Elegir
            </option>
            {cats.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </SelectField>
          <TextField label="Código institucional" value={v.institutional_code} onChange={set('institutional_code')} error={errors.institutional_code} hint="Opcional" />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField label="Tipo de documento" value={v.document_type} onChange={set('document_type')}>
            {Object.entries(DOC_TYPE).map(([k, l]) => (
              <option key={k} value={k}>
                {l}
              </option>
            ))}
          </SelectField>
          <TextField
            label="Número de documento"
            value={v.document_number}
            onChange={set('document_number')}
            error={errors.document_number}
            autoComplete="off"
            hint={person ? `Actual ${person.document_masked}. Déjalo vacío para no cambiarlo.` : 'Se guarda cifrado.'}
          />
        </div>
        <TextField label="Observaciones" value={v.notes} onChange={set('notes')} hint="Opcional. Solo información autorizada." />
        {errors.form && (
          <p role="alert" className="text-sm text-danger">
            {errors.form}
          </p>
        )}
        <div className="mt-2 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            Cancelar
          </Button>
          <Button type="submit" loading={saving}>
            {person ? 'Guardar cambios' : 'Registrar persona'}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
