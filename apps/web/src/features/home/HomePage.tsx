import { KeyRound } from 'lucide-react'
import { Link } from 'react-router'
import { NAV } from '@/app/AppLayout'
import { useCan, useSession } from '@/features/auth/session'
import { formatDateTime } from '@/lib/format'

/** Fase en la que se entrega cada módulo (docs/06-plan-pruebas.md). */
const PHASE: Record<string, number> = {
  '/dashboard': 2,
  '/personas': 2,
  '/residentes': 2,
  '/reconocimiento': 3,
  '/movimientos': 4,
  '/alertas': 5,
  '/camaras': 5,
  '/monitoreo': 5,
  '/visitantes': 4,
  '/reportes': 6,
  '/auditoria': 6,
  '/configuracion': 6,
}

export function HomePage() {
  const { data: me } = useSession()
  const can = useCan()
  if (!me) return null
  const modules = NAV.filter((n) => n.perm !== null && can(n.perm))
  const firstName = me.user.full_name.split(' ')[0]

  return (
    <div className="mx-auto max-w-4xl">
      <h1 className="text-2xl font-semibold">Hola, {firstName}</h1>
      <p className="mt-1 text-sm text-muted">Has iniciado sesión como {me.user.role.name.toLowerCase()}.</p>

      <section aria-labelledby="cuenta" className="mt-8 rounded-panel border border-line bg-surface">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4">
          <h2 id="cuenta" className="font-semibold">
            Tu cuenta
          </h2>
          <Link
            to="/cambiar-contrasena"
            className="inline-flex items-center gap-2 rounded-control px-3 py-1.5 text-sm font-medium text-accent hover:bg-accent-soft"
          >
            <KeyRound className="size-4" />
            Cambiar contraseña
          </Link>
        </div>
        <dl className="grid gap-x-8 gap-y-4 px-5 py-5 text-sm sm:grid-cols-2">
          <Item label="Nombre" value={me.user.full_name} />
          <Item label="Usuario" value={me.user.username} />
          <Item label="Correo" value={me.user.email} />
          <Item label="Rol" value={me.user.role.name} />
          <Item label="Sesión iniciada" value={formatDateTime(me.user.last_login_at)} />
          <Item label="Cuenta creada" value={formatDateTime(me.user.created_at)} />
        </dl>
      </section>

      <section aria-labelledby="modulos" className="mt-8">
        <h2 id="modulos" className="font-semibold">
          Módulos a los que tienes acceso
        </h2>
        <ul className="mt-3 divide-y divide-line rounded-panel border border-line bg-surface">
          {modules.map(({ to, label, icon: Icon, ready }) => (
            <li key={to} className="flex items-center gap-3 px-5 py-3 text-sm">
              <Icon className="size-4 text-muted" aria-hidden />
              {ready ? (
                <Link to={to} className="font-medium hover:text-accent">
                  {label}
                </Link>
              ) : (
                <span>{label}</span>
              )}
              <span className="ml-auto text-xs text-muted">
                {ready ? 'Disponible' : `Se habilita en la fase ${PHASE[to] ?? '—'}`}
              </span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}

function Item({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-muted">{label}</dt>
      <dd className="mt-0.5 truncate font-medium">{value}</dd>
    </div>
  )
}
