import { KeyRound } from 'lucide-react'
import { Link } from 'react-router'
import { useSession } from '@/features/auth/session'
import { formatDateTime } from '@/lib/format'

export function HomePage() {
  const { data: me } = useSession()
  if (!me) return null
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
