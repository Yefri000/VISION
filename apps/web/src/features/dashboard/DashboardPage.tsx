import { useQuery } from '@tanstack/react-query'
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Link } from 'react-router'
import { PageHeader, Panel, Stat } from '@/components/common'
import { Badge } from '@/components/ui/Badge'
import { useCan } from '@/features/auth/session'
import { api } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import { AUTH_RESULT, DIRECTION } from '@/lib/labels'
import { useLiveInvalidation } from '@/lib/live'
import type { Movement } from '@/lib/types2'

type Dashboard = {
  generated_at: string
  persons_total: number
  residents_active: number
  staff_active: number
  visitors: number
  entries_today: number
  exits_today: number
  inside: number
  alerts_pending: number
  reviews_pending: number
  cameras_online: number
  cameras_offline: number
  hourly: { hour: number; in: number; out: number }[]
  daily: { date: string; in: number; out: number }[]
  recent: Movement[]
}

const day = new Intl.DateTimeFormat('es-BO', { weekday: 'short', day: 'numeric' })

export function DashboardPage() {
  useLiveInvalidation()
  const can = useCan()
  const q = useQuery({ queryKey: ['dashboard'], queryFn: () => api<Dashboard>('/dashboard'), refetchInterval: 60_000 })
  if (q.isPending) return <div className="h-64 animate-pulse rounded-panel bg-surface-2" />
  if (q.isError) return <p className="text-danger">{q.error.message}</p>
  const d = q.data
  const noMovements = d.hourly.every((h) => h.in + h.out === 0)

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader title="Dashboard" description={`Actualizado: ${formatDateTime(d.generated_at)}. Se refresca con cada movimiento y cada minuto.`} />

      <Panel>
        <div className="grid grid-cols-2 gap-x-6 gap-y-6 p-5 sm:grid-cols-4">
          <Stat label="Dentro de la institución" value={d.inside} hint="Según movimientos confirmados" />
          <Stat label="Entradas hoy" value={d.entries_today} />
          <Stat label="Salidas hoy" value={d.exits_today} />
          <Stat label="Alertas pendientes" value={d.alerts_pending} tone={d.alerts_pending ? 'danger' : undefined}
            hint={can('alerts.view') && d.alerts_pending ? <Link className="text-accent hover:underline" to="/alertas">Ver alertas</Link> : undefined} />
        </div>
        <div className="grid grid-cols-2 gap-x-6 gap-y-6 border-t border-line p-5 sm:grid-cols-4">
          <Stat label="Personas registradas" value={d.persons_total} />
          <Stat label="Residentes activos" value={d.residents_active} />
          <Stat label="Personal activo" value={d.staff_active} />
          <Stat label="Visitantes registrados" value={d.visitors} />
        </div>
        <div className="grid grid-cols-2 gap-x-6 gap-y-6 border-t border-line p-5 sm:grid-cols-4">
          <Stat label="Cámaras conectadas" value={d.cameras_online} tone={d.cameras_online ? 'ok' : undefined} />
          <Stat label="Cámaras sin conexión" value={d.cameras_offline} tone={d.cameras_offline ? 'danger' : undefined} />
          <Stat label="Coincidencias por revisar" value={d.reviews_pending}
            hint={can('recognition.review') && d.reviews_pending ? <Link className="text-accent hover:underline" to="/reconocimiento">Revisar</Link> : undefined} />
        </div>
      </Panel>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Panel title="Movimientos de hoy por hora">
          <div className="h-64 p-4">
            {noMovements ? (
              <p className="grid h-full place-items-center text-sm text-muted">Todavía no hay movimientos hoy.</p>
            ) : (
              <Chart data={d.hourly.map((h) => ({ label: `${h.hour}h`, Entradas: h.in, Salidas: h.out }))} />
            )}
          </div>
        </Panel>
        <Panel title="Últimos 7 días">
          <div className="h-64 p-4">
            <Chart data={d.daily.map((x) => ({ label: day.format(new Date(`${x.date}T12:00:00`)), Entradas: x.in, Salidas: x.out }))} />
          </div>
        </Panel>
      </div>

      {can('movements.view') && (
        <Panel title="Actividad reciente" className="mt-6" actions={<Link to="/movimientos" className="text-sm text-accent hover:underline">Ver todos</Link>}>
          {d.recent.length === 0 ? (
            <p className="px-5 py-8 text-center text-sm text-muted">Aún no se registran movimientos.</p>
          ) : (
            <ul className="divide-y divide-line">
              {d.recent.map((m) => (
                <li key={m.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3 text-sm">
                  <span className="tabular w-36 text-muted">{formatDateTime(m.occurred_at)}</span>
                  <Badge tone={m.direction === 'in' ? 'accent' : 'neutral'}>{DIRECTION[m.direction]}</Badge>
                  <span className="min-w-0 flex-1 truncate font-medium">{m.person_name ?? 'Persona desconocida'}</span>
                  <span className="text-muted">{m.access_point_name}</span>
                  <Badge tone={m.authorization_result === 'denied' ? 'danger' : m.authorization_result === 'authorized' ? 'ok' : 'neutral'}>
                    {AUTH_RESULT[m.authorization_result]}
                  </Badge>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      )}
    </div>
  )
}

function Chart({ data }: { data: { label: string; Entradas: number; Salidas: number }[] }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data} margin={{ top: 4, right: 4, left: -18, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="var(--line)" />
        <XAxis dataKey="label" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} tickLine={false} axisLine={false} interval="preserveStartEnd" />
        <YAxis allowDecimals={false} tick={{ fill: 'var(--text-muted)', fontSize: 11 }} tickLine={false} axisLine={false} />
        <Tooltip cursor={{ fill: 'var(--surface-2)' }} contentStyle={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 8, color: 'var(--text)', fontSize: 12 }} />
        <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12, color: 'var(--text-muted)' }} />
        <Bar dataKey="Entradas" fill="var(--accent)" radius={[3, 3, 0, 0]} maxBarSize={18} />
        <Bar dataKey="Salidas" fill="var(--text-muted)" radius={[3, 3, 0, 0]} maxBarSize={18} />
      </BarChart>
    </ResponsiveContainer>
  )
}
