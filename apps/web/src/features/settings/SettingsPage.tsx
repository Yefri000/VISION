import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import { PageHeader, Panel } from '@/components/common'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { TextField } from '@/components/ui/Field'
import { useCan } from '@/features/auth/session'
import { api } from '@/lib/api'
import { formatDateTime } from '@/lib/format'

type Setting = { key: string; value: number; default: number; min: number; max: number; label: string; help: string; unit: string; integer: boolean }
type Run = { id: string; started_at: string; finished_at: string | null; status: string; cutoff_at: string; counts: Record<string, number>; files_deleted: number; errors: string[] }

const COUNT_LABEL: Record<string, string> = {
  movements: 'movimientos', recognition_events: 'detecciones', alerts: 'alertas', camera_status_events: 'eventos de cámara',
  evidence_files: 'evidencias', orphans_found: 'archivos huérfanos',
}

export function SettingsPage() {
  const can = useCan()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['settings'], queryFn: () => api<Setting[]>('/settings') })
  const runs = useQuery({ queryKey: ['maintenance-runs'], queryFn: () => api<Run[]>('/maintenance/runs'), enabled: can('maintenance.view') })
  const [values, setValues] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { if (q.data) setValues(Object.fromEntries(q.data.map((s) => [s.key, String(s.value)]))) }, [q.data])
  const manage = can('settings.manage')
  const dirty = q.data?.some((s) => String(s.value) !== values[s.key])

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader title="Configuración" description="Parámetros del reconocimiento, los movimientos y las cámaras. Los valores iniciales son propuestas a calibrar con pruebas reales." />
      <Panel title="Parámetros operativos">
        <div className="grid gap-5 p-5 sm:grid-cols-2">
          {q.data?.map((s) => (
            <TextField
              key={s.key}
              label={s.unit ? `${s.label} (${s.unit})` : s.label}
              type="number"
              step={s.integer ? 1 : 0.01}
              min={s.min}
              max={s.max}
              value={values[s.key] ?? ''}
              disabled={!manage}
              onChange={(e) => setValues((v) => ({ ...v, [s.key]: e.target.value }))}
              hint={`${s.help} Entre ${s.min} y ${s.max}; por defecto ${s.default}.`}
            />
          ))}
        </div>
        {manage && (
          <div className="flex items-center justify-end gap-3 border-t border-line px-5 py-3">
            {error && <p role="alert" className="mr-auto text-sm text-danger">{error}</p>}
            <Button disabled={!dirty} loading={saving} onClick={async () => {
              setSaving(true)
              setError('')
              try {
                await api('/settings', { method: 'PUT', body: Object.fromEntries(Object.entries(values).map(([k, v]) => [k, Number(v)])) })
                qc.invalidateQueries({ queryKey: ['settings'] })
                toast.success('Configuración guardada. El servicio de visión la aplica en segundos.')
              } catch (e) { setError(e instanceof Error ? e.message : 'No se pudo guardar.') } finally { setSaving(false) }
            }}>Guardar cambios</Button>
          </div>
        )}
      </Panel>

      {can('maintenance.view') && (
        <Panel title="Depuración automática de tres meses" className="mt-6">
          <p className="border-b border-line px-5 py-3 text-sm text-muted">
            Se ejecuta cada día a las 03:00. Elimina los movimientos, detecciones, alertas y evidencias cuyo vencimiento individual ya pasó, junto con sus archivos.
          </p>
          {runs.data?.length === 0 && <p className="px-5 py-8 text-center text-sm text-muted">Todavía no hay ejecuciones. Se registran cuando el servicio de mantenimiento está en marcha.</p>}
          <ul className="divide-y divide-line">
            {runs.data?.map((r) => (
              <li key={r.id} className="px-5 py-3 text-sm">
                <div className="flex flex-wrap items-center gap-3">
                  <span className="tabular">{formatDateTime(r.started_at)}</span>
                  <Badge tone={r.status === 'success' ? 'ok' : r.status === 'running' ? 'accent' : 'danger'}>
                    {{ success: 'Correcta', partial: 'Parcial', failed: 'Fallida', running: 'En curso' }[r.status] ?? r.status}
                  </Badge>
                  <span className="text-muted">
                    {Object.entries(r.counts).filter(([, n]) => n > 0).map(([k, n]) => `${n} ${COUNT_LABEL[k] ?? k}`).join(', ') || 'Nada vencido'}
                    {r.files_deleted > 0 && `; ${r.files_deleted} archivos borrados`}
                  </span>
                </div>
                {r.errors.length > 0 && <p className="mt-1 text-xs text-danger">{r.errors.slice(0, 3).join(' | ')}</p>}
              </li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  )
}
