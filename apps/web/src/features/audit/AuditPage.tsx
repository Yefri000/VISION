import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Download, ShieldCheck } from 'lucide-react'
import { useDeferredValue, useEffect, useState } from 'react'
import { toast } from 'sonner'
import { DataTable, FilterSelect, PageHeader, Pager, SearchInput } from '@/components/common'
import { Button } from '@/components/ui/Button'
import { useCan } from '@/features/auth/session'
import { api } from '@/lib/api'
import { downloadFile } from '@/lib/download'
import { formatDateTime } from '@/lib/format'
import type { Page } from '@/lib/types'

type Row = { id: number; occurred_at: string; actor_label: string | null; action: string; entity_type: string | null; entity_id: string | null; ip: string | null; details: Record<string, unknown> }

const GROUPS: [string, string][] = [
  ['', 'Todas las acciones'], ['auth.', 'Sesiones e intentos'], ['users.', 'Usuarios'], ['persons.', 'Personas'],
  ['movements.', 'Movimientos'], ['alerts.', 'Alertas'], ['cameras.', 'Cámaras'], ['visitors.', 'Visitantes'],
  ['reports.', 'Reportes'], ['settings.', 'Configuración'], ['maintenance.', 'Mantenimiento'], ['evidence.', 'Evidencias'],
]

const ACTION: Record<string, string> = {
  'auth.login_success': 'Inició sesión', 'auth.login_failed': 'Intento fallido', 'auth.lockout': 'Bloqueo temporal',
  'auth.login_blocked': 'Intento durante bloqueo', 'auth.logout': 'Cerró sesión', 'auth.password_changed': 'Cambió su contraseña',
  'users.create': 'Creó usuario', 'users.update': 'Editó usuario', 'users.disable': 'Desactivó usuario', 'users.enable': 'Activó usuario',
  'users.delete': 'Eliminó usuario', 'users.role_change': 'Cambió rol', 'users.password_reset': 'Restableció contraseña',
  'users.permissions_change': 'Cambió permisos', 'persons.create': 'Registró persona', 'persons.update': 'Editó persona',
  'persons.status': 'Cambió estado de persona', 'persons.view_sensitive': 'Vio documento', 'persons.face_reference_add': 'Añadió referencia facial',
  'movements.manual': 'Registro manual', 'reports.export': 'Exportó reporte', 'evidence.view': 'Vio evidencia',
  'maintenance.retention_run': 'Depuración de 3 meses', 'settings.update': 'Cambió configuración', 'audit.verify': 'Verificó la auditoría',
}

export function AuditPage() {
  const can = useCan()
  const [action, setAction] = useState('')
  const [actor, setActor] = useState('')
  const actorQ = useDeferredValue(actor.trim())
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [page, setPage] = useState(1)
  const [verifying, setVerifying] = useState(false)
  useEffect(() => setPage(1), [action, actorQ, start, end])
  const list = useQuery({
    queryKey: ['audit', { action, actorQ, start, end, page }],
    queryFn: () => api<Page<Row>>('/audit', { params: { action, actor: actorQ, start, end, page, page_size: 50 } }),
    placeholderData: keepPreviousData,
  })
  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Auditoría"
        description="Registro de solo inserción encadenado por hash: cualquier modificación posterior se detecta al verificar."
        actions={
          <>
            {can('audit.export') && (
              <Button variant="secondary" onClick={async () => {
                try {
                  const today = new Date().toLocaleDateString('sv-SE', { timeZone: 'America/La_Paz' })
                  toast.success(`Descargado ${await downloadFile('/reports/audit', { fmt: 'xlsx', period: 'custom', start: start || today, end: end || today })}`)
                } catch (e) { toast.error(e instanceof Error ? e.message : 'No se pudo exportar.') }
              }}><Download className="size-4" />Exportar</Button>
            )}
            <Button loading={verifying} onClick={async () => {
              setVerifying(true)
              try {
                const r = await api<{ ok: boolean; first_invalid_id: number | null; rows: number }>('/audit/verify', { method: 'POST' })
                if (r.ok) toast.success(`Cadena íntegra: ${r.rows} registros verificados.`)
                else toast.error(`Cadena alterada a partir del registro ${r.first_invalid_id}.`)
              } finally { setVerifying(false) }
            }}><ShieldCheck className="size-4" />Verificar integridad</Button>
          </>
        }
      />
      <div className="flex flex-wrap items-end gap-3">
        <SearchInput value={actor} onChange={setActor} placeholder="Filtrar por usuario" />
        <FilterSelect label="Acción" value={action} onChange={setAction}>
          {GROUPS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </FilterSelect>
        <label className="flex items-center gap-2 text-sm text-muted">Desde<input type="date" value={start} onChange={(e) => setStart(e.target.value)} className="h-10 rounded-control border border-line-strong bg-surface px-2 text-text" /></label>
        <label className="flex items-center gap-2 text-sm text-muted">Hasta<input type="date" value={end} onChange={(e) => setEnd(e.target.value)} className="h-10 rounded-control border border-line-strong bg-surface px-2 text-text" /></label>
      </div>
      <div className="mt-4">
        <DataTable
          minWidth={860}
          head={<><th className="w-16">N.º</th><th>Fecha y hora</th><th>Usuario</th><th>Acción</th><th>Detalle</th><th>IP</th></>}
          loading={list.isPending}
          error={list.error}
          fetching={list.isFetching}
          empty={list.data?.items.length === 0 ? { title: 'Sin registros con estos filtros' } : null}
        >
          {list.data?.items.map((r) => (
            <tr key={r.id} className="align-top">
              <td className="tabular px-4 py-2.5 text-muted">{r.id}</td>
              <td className="tabular whitespace-nowrap px-4 py-2.5">{formatDateTime(r.occurred_at)}</td>
              <td className="px-4 py-2.5">{r.actor_label ?? 'Sistema'}</td>
              <td className="px-4 py-2.5">{ACTION[r.action] ?? r.action}<span className="block text-xs text-muted">{r.action}</span></td>
              <td className="max-w-80 px-4 py-2.5 text-xs text-muted"><span className="line-clamp-3 break-all">{Object.keys(r.details).length ? JSON.stringify(r.details) : '—'}</span></td>
              <td className="tabular px-4 py-2.5 text-muted">{r.ip ?? '—'}</td>
            </tr>
          ))}
        </DataTable>
        {list.data && <Pager page={page} pageSize={50} total={list.data.total} onPage={setPage} />}
      </div>
    </div>
  )
}
