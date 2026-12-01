import { useQuery } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'
import { PageHeader, Panel, PersonPicker } from '@/components/common'
import { Button } from '@/components/ui/Button'
import { SelectField, TextField } from '@/components/ui/Field'
import { cn } from '@/components/ui/cn'
import { api } from '@/lib/api'
import { downloadFile } from '@/lib/download'

type Kind = { kind: string; title: string; allowed: boolean }

const DESCRIPTION: Record<string, string> = {
  movements: 'Cada entrada y salida con su identificación y autorización.',
  person: 'Historial de una persona en el periodo.',
  access_points: 'Entradas, salidas y denegaciones por punto de acceso.',
  unknowns: 'Rostros desconocidos o inciertos detectados.',
  alerts: 'Alertas con tipo, prioridad, estado y cierre.',
  cameras: 'Porcentaje del tiempo en que cada cámara estuvo conectada.',
  summary: 'Totales diarios de entradas, salidas y alertas.',
  audit: 'Acciones registradas en la auditoría de seguridad.',
}

const FORMATS: [string, string][] = [['pdf', 'PDF'], ['xlsx', 'Excel'], ['csv', 'CSV']]

export function ReportsPage() {
  const catalog = useQuery({ queryKey: ['report-catalog'], queryFn: () => api<Kind[]>('/reports/catalog') })
  const [kind, setKind] = useState('movements')
  const [period, setPeriod] = useState('daily')
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [person, setPerson] = useState<{ id: string; name: string } | null>(null)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const allowed = (catalog.data ?? []).filter((k) => k.allowed)

  async function run(fmt: string) {
    setError('')
    if (period === 'custom' && (!start || !end)) return setError('Elige las fechas de inicio y fin.')
    if (kind === 'person' && !person) return setError('Elige la persona.')
    setBusy(fmt)
    try {
      const name = await downloadFile(`/reports/${kind}`, { fmt, period, start: period === 'custom' ? start : undefined, end: period === 'custom' ? end : undefined, person_id: person?.id })
      toast.success(`Descargado ${name}`)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo generar el reporte.')
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="mx-auto max-w-5xl">
      <PageHeader title="Reportes" description="Se generan en el servidor con los datos vigentes (últimos tres meses) y cada exportación queda registrada en la auditoría." />
      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <Panel title="Tipo de reporte">
          <ul className="divide-y divide-line">
            {allowed.map((k) => (
              <li key={k.kind}>
                <label className={cn('flex cursor-pointer items-start gap-3 px-5 py-3.5', kind === k.kind && 'bg-accent-soft/50')}>
                  <input type="radio" name="kind" checked={kind === k.kind} onChange={() => setKind(k.kind)} className="mt-1 accent-[var(--accent)]" />
                  <span>
                    <span className="block text-sm font-medium">{k.title}</span>
                    <span className="block text-sm text-muted">{DESCRIPTION[k.kind]}</span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title="Periodo y formato" className="self-start">
          <div className="flex flex-col gap-4 p-5">
            <SelectField label="Periodo" value={period} onChange={(e) => setPeriod(e.target.value)}>
              <option value="daily">Hoy</option>
              <option value="weekly">Esta semana</option>
              <option value="monthly">Este mes</option>
              <option value="custom">Personalizado</option>
            </SelectField>
            {period === 'custom' && (
              <div className="grid grid-cols-2 gap-3">
                <TextField label="Desde" type="date" value={start} onChange={(e) => setStart(e.target.value)} />
                <TextField label="Hasta" type="date" value={end} min={start || undefined} onChange={(e) => setEnd(e.target.value)} />
              </div>
            )}
            {kind === 'person' && <PersonPicker label="Persona" value={person} onChange={setPerson} />}
            {error && <p role="alert" className="text-sm text-danger">{error}</p>}
            <div className="flex flex-col gap-2">
              {FORMATS.map(([f, l]) => (
                <Button key={f} variant={f === 'pdf' ? 'primary' : 'secondary'} loading={busy === f} disabled={Boolean(busy)} onClick={() => run(f)}>
                  <Download className="size-4" />
                  Descargar {l}
                </Button>
              ))}
            </div>
          </div>
        </Panel>
      </div>
    </div>
  )
}
