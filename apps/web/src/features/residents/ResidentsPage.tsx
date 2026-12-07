import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'
import { DataTable, FilterSelect, PageHeader, Pager, Panel } from '@/components/common'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Dialog } from '@/components/ui/Dialog'
import { SelectField, TextField } from '@/components/ui/Field'
import { cn } from '@/components/ui/cn'
import { useCan } from '@/features/auth/session'
import { ConfirmDialog } from '@/features/users/dialogs'
import { api, ApiError } from '@/lib/api'
import type { Page } from '@/lib/types'
import type { Group, Person, Unit } from '@/lib/types2'
import { StatusBadge } from '../persons/PersonsPage'

export function ResidentsPage() {
  const can = useCan()
  const qc = useQueryClient()
  const units = useQuery({ queryKey: ['units'], queryFn: () => api<Unit[]>('/units') })
  const groups = useQuery({ queryKey: ['groups'], queryFn: () => api<Group[]>('/groups') })
  const [unitId, setUnitId] = useState('')
  const [year, setYear] = useState('')
  const [groupId, setGroupId] = useState('')
  const [page, setPage] = useState(1)
  const [unitForm, setUnitForm] = useState<Unit | 'new' | null>(null)
  const [removing, setRemoving] = useState<{ kind: 'unit' | 'group'; id: string; name: string } | null>(null)
  const [groupForm, setGroupForm] = useState<Group | 'new' | null>(null)
  useEffect(() => setPage(1), [unitId, year, groupId])
  const manage = can('residents.manage')
  const refresh = () => ['units', 'groups', 'persons'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))

  const residents = useQuery({
    queryKey: ['persons', 'residents', { unitId, year, groupId, page }],
    queryFn: () =>
      api<Page<Person>>('/persons', {
        params: { category: 'resident', unit_id: unitId, academic_year: year, group_id: groupId, page, page_size: 20 },
      }),
    placeholderData: keepPreviousData,
  })
  const visibleGroups = (groups.data ?? []).filter((g) => (!unitId || g.unit_id === unitId) && (!year || String(g.academic_year) === year))
  const years = [...new Set((groups.data ?? []).map((g) => g.academic_year))].sort()
  const total = (units.data ?? []).reduce((n, u) => n + u.residents, 0)

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Residentes"
        description={`${total} residentes activos asignados. Organiza unidades y grupos por año; asigna personas desde su ficha.`}
        actions={
          manage && (
            <>
              <Button variant="secondary" onClick={() => setGroupForm('new')} disabled={!units.data?.length}>
                <Plus className="size-4" />
                Nuevo grupo
              </Button>
              <Button onClick={() => setUnitForm('new')}>
                <Plus className="size-4" />
                Nueva unidad
              </Button>
            </>
          )
        }
      />
      <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
        <Panel title="Unidades y grupos">
          {units.data?.length === 0 && <p className="px-5 py-8 text-sm text-muted">Crea la primera unidad para organizar a los residentes.</p>}
          <ul className="divide-y divide-line">
            {units.data?.map((u) => (
              <li key={u.id} className="px-3 py-2">
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => { setUnitId(unitId === u.id ? '' : u.id); setGroupId('') }}
                    className={cn('flex-1 rounded-control px-2 py-1.5 text-left text-sm', unitId === u.id ? 'bg-accent-soft text-accent' : 'hover:bg-surface-2')}
                  >
                    <span className="font-medium">{u.name}</span>
                    <span className="tabular ml-2 text-xs text-muted">{u.residents} residentes</span>
                    {!u.is_active && <Badge>Inactiva</Badge>}
                  </button>
                  {manage && (
                    <Button variant="ghost" size="icon" aria-label={`Editar ${u.name}`} onClick={() => setUnitForm(u)}>
                      <Pencil className="size-3.5" />
                    </Button>
                  )}
                </div>
                <ul className="ml-3 mt-1 border-l border-line pl-2">
                  {groups.data?.filter((g) => g.unit_id === u.id).map((g) => (
                    <li key={g.id} className="flex items-center gap-1">
                      <button
                        onClick={() => { setUnitId(u.id); setGroupId(groupId === g.id ? '' : g.id) }}
                        className={cn('flex-1 rounded-control px-2 py-1 text-left text-sm', groupId === g.id ? 'text-accent' : 'text-muted hover:text-text')}
                      >
                        {g.name}, {g.academic_year}.º año <span className="tabular text-xs">({g.residents})</span>
                      </button>
                      {manage && (
                        <Button variant="ghost" size="icon" aria-label={`Editar ${g.name}`} onClick={() => setGroupForm(g)}>
                          <Pencil className="size-3.5" />
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </Panel>

        <div>
          <div className="flex flex-wrap gap-3">
            <FilterSelect label="Año" value={year} onChange={(v) => { setYear(v); setGroupId('') }}>
              <option value="">Todos los años</option>
              {years.map((y) => (
                <option key={y} value={y}>
                  {y}.º año
                </option>
              ))}
            </FilterSelect>
            <FilterSelect label="Grupo" value={groupId} onChange={setGroupId}>
              <option value="">Todos los grupos</option>
              {visibleGroups.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.unit_name}, {g.name}
                </option>
              ))}
            </FilterSelect>
          </div>
          <div className="mt-4">
            <DataTable
              minWidth={560}
              head={<><th>Residente</th><th>Unidad y grupo</th><th>Estado</th><th>Presencia</th></>}
              loading={residents.isPending}
              error={residents.error}
              fetching={residents.isFetching}
              empty={residents.data?.items.length === 0 ? { title: 'No hay residentes con estos filtros' } : null}
            >
              {residents.data?.items.map((p) => (
                <tr key={p.id}>
                  <td className="px-4 py-2.5">
                    <Link to={`/personas/${p.id}`} className="font-medium hover:text-accent">
                      {p.last_names}, {p.first_names}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5 text-muted">{p.group ? `${p.group.unit_name}, ${p.group.name} (${p.group.academic_year}.º año)` : 'Sin asignar'}</td>
                  <td className="px-4 py-2.5"><StatusBadge status={p.status} /></td>
                  <td className="px-4 py-2.5 text-muted">{p.inside === true ? 'Dentro' : p.inside === false ? 'Fuera' : 'Sin registro'}</td>
                </tr>
              ))}
            </DataTable>
            {residents.data && <Pager page={page} pageSize={20} total={residents.data.total} onPage={setPage} />}
          </div>
        </div>
      </div>
      <UnitDialog value={unitForm} onClose={() => setUnitForm(null)} onSaved={refresh}
        onDelete={(u) => { setUnitForm(null); setRemoving({ kind: 'unit', id: u.id, name: u.name }) }} />
      <GroupDialog value={groupForm} units={units.data ?? []} onClose={() => setGroupForm(null)} onSaved={refresh}
        onDelete={(g) => { setGroupForm(null); setRemoving({ kind: 'group', id: g.id, name: `${g.name}, ${g.academic_year}.º año` }) }} />
      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(o) => !o && setRemoving(null)}
        title={removing?.kind === 'unit' ? `Eliminar la unidad ${removing.name}` : `Eliminar el grupo ${removing?.name ?? ''}`}
        description={removing?.kind === 'unit'
          ? 'Solo se puede eliminar una unidad sin grupos. La eliminación queda en la auditoría y no se puede deshacer.'
          : 'Solo se puede eliminar un grupo sin residentes asignados; se borra también su historial de asignaciones. Queda en la auditoría y no se puede deshacer.'}
        confirmLabel="Eliminar"
        danger
        onConfirm={async () => {
          if (!removing) return
          await api(removing.kind === 'unit' ? `/units/${removing.id}` : `/groups/${removing.id}`, { method: 'DELETE' })
          if (removing.kind === 'unit' && unitId === removing.id) setUnitId('')
          if (removing.kind === 'group' && groupId === removing.id) setGroupId('')
          toast.success(removing.kind === 'unit' ? 'Unidad eliminada.' : 'Grupo eliminado.')
          refresh()
        }}
      />
    </div>
  )
}

function useForm<T extends Record<string, unknown>>(initial: T, open: boolean) {
  const [v, setV] = useState(initial)
  const [errors, setErrors] = useState<Record<string, string>>({})
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { if (open) { setV(initial); setErrors({}) } }, [open])
  return { v, setV, errors, setErrors }
}

async function save(fn: () => Promise<unknown>, setErrors: (e: Record<string, string>) => void, done: () => void) {
  try {
    await fn()
    done()
  } catch (err) {
    if (err instanceof ApiError && err.fieldErrors.length) setErrors(Object.fromEntries(err.fieldErrors.map((f) => [f.field ?? 'form', f.message])))
    else setErrors({ form: err instanceof Error ? err.message : 'No se pudo guardar.' })
  }
}

function UnitDialog({ value, onClose, onSaved, onDelete }: { value: Unit | 'new' | null; onClose: () => void; onSaved: () => void; onDelete: (u: Unit) => void }) {
  const unit = value && value !== 'new' ? value : null
  const { v, setV, errors, setErrors } = useForm(
    { code: unit?.code ?? '', name: unit?.name ?? '', description: unit?.description ?? '', is_active: unit?.is_active ?? true },
    value !== null,
  )
  const [busy, setBusy] = useState(false)
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!v.code.trim() || v.name.trim().length < 2) return setErrors({ code: v.code.trim() ? '' : 'Escribe un código.', name: v.name.trim().length < 2 ? 'Escribe el nombre.' : '' })
    setBusy(true)
    await save(() => api(unit ? `/units/${unit.id}` : '/units', { method: unit ? 'PATCH' : 'POST', body: v }), setErrors, () => {
      toast.success(unit ? 'Unidad actualizada.' : 'Unidad creada.')
      onSaved()
      onClose()
    })
    setBusy(false)
  }
  return (
    <Dialog open={value !== null} onOpenChange={(o) => !o && onClose()} title={unit ? 'Editar unidad' : 'Nueva unidad'}>
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <div className="grid gap-4 sm:grid-cols-[8rem_1fr]">
          <TextField label="Código" value={v.code} onChange={(e) => setV({ ...v, code: e.target.value })} error={errors.code} autoFocus />
          <TextField label="Nombre" value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} error={errors.name} />
        </div>
        <TextField label="Descripción" value={v.description} onChange={(e) => setV({ ...v, description: e.target.value })} hint="Opcional" />
        <label className="flex items-center gap-2.5 text-sm">
          <input type="checkbox" checked={v.is_active} onChange={(e) => setV({ ...v, is_active: e.target.checked })} className="size-4 accent-[var(--accent)]" />
          Unidad activa
        </label>
        {errors.form && <p role="alert" className="text-sm text-danger">{errors.form}</p>}
        <div className="flex justify-end gap-2">
          {unit && <DeleteButton onClick={() => onDelete(unit)} />}
          <Button variant="secondary" onClick={onClose}>Cancelar</Button>
          <Button type="submit" loading={busy}>{unit ? 'Guardar' : 'Crear unidad'}</Button>
        </div>
      </form>
    </Dialog>
  )
}

function GroupDialog({ value, units, onClose, onSaved, onDelete }: { value: Group | 'new' | null; units: Unit[]; onClose: () => void; onSaved: () => void; onDelete: (g: Group) => void }) {
  const group = value && value !== 'new' ? value : null
  const { v, setV, errors, setErrors } = useForm(
    { unit_id: group?.unit_id ?? units[0]?.id ?? '', name: group?.name ?? '', academic_year: group?.academic_year ?? 1, is_active: group?.is_active ?? true },
    value !== null,
  )
  const [busy, setBusy] = useState(false)
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!v.name.trim()) return setErrors({ name: 'Escribe el nombre del grupo.' })
    setBusy(true)
    await save(() => api(group ? `/groups/${group.id}` : '/groups', { method: group ? 'PATCH' : 'POST', body: v }), setErrors, () => {
      toast.success(group ? 'Grupo actualizado.' : 'Grupo creado.')
      onSaved()
      onClose()
    })
    setBusy(false)
  }
  return (
    <Dialog open={value !== null} onOpenChange={(o) => !o && onClose()} title={group ? 'Editar grupo' : 'Nuevo grupo'}>
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <SelectField label="Unidad" value={v.unit_id} onChange={(e) => setV({ ...v, unit_id: e.target.value })}>
          {units.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
        </SelectField>
        <div className="grid gap-4 sm:grid-cols-[1fr_9rem]">
          <TextField label="Nombre del grupo" value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} error={errors.name} autoFocus />
          <SelectField label="Año" value={String(v.academic_year)} onChange={(e) => setV({ ...v, academic_year: Number(e.target.value) })}>
            {[1, 2, 3, 4, 5, 6].map((y) => <option key={y} value={y}>{y}.º año</option>)}
          </SelectField>
        </div>
        <label className="flex items-center gap-2.5 text-sm">
          <input type="checkbox" checked={v.is_active} onChange={(e) => setV({ ...v, is_active: e.target.checked })} className="size-4 accent-[var(--accent)]" />
          Grupo activo
        </label>
        {errors.form && <p role="alert" className="text-sm text-danger">{errors.form}</p>}
        <div className="flex justify-end gap-2">
          {group && <DeleteButton onClick={() => onDelete(group)} />}
          <Button variant="secondary" onClick={onClose}>Cancelar</Button>
          <Button type="submit" loading={busy}>{group ? 'Guardar' : 'Crear grupo'}</Button>
        </div>
      </form>
    </Dialog>
  )
}

export function DeleteButton({ onClick }: { onClick: () => void }) {
  return (
    <Button variant="ghost" className="mr-auto text-danger" onClick={onClick}>
      <Trash2 className="size-4" />
      Eliminar
    </Button>
  )
}
