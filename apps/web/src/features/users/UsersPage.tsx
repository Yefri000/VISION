import { Menu } from '@base-ui/react/menu'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, MoreHorizontal, Plus, Search, UserX } from 'lucide-react'
import { useDeferredValue, useState } from 'react'
import { toast } from 'sonner'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { controlClass, inputClass } from '@/components/ui/Field'
import { cn } from '@/components/ui/cn'
import { useCan, useSession } from '@/features/auth/session'
import { api } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import type { Override, Page, Permission, Role, User, UserPermissions } from '@/lib/types'
import { ConfirmDialog, PermissionsDialog, TempPasswordDialog, UserFormDialog, type UserFormValues } from './dialogs'

const PAGE_SIZE = 20

type Pending =
  | { kind: 'disable' | 'enable' | 'reset' | 'delete'; user: User }
  | null

export function UsersPage() {
  const [tab, setTab] = useState<'users' | 'roles'>('users')
  return (
    <div className="mx-auto max-w-6xl">
      <h1 className="text-2xl font-semibold">Usuarios y roles</h1>
      <div role="tablist" aria-label="Secciones" className="mt-5 flex gap-1 border-b border-line">
        {(
          [
            ['users', 'Usuarios'],
            ['roles', 'Roles y permisos'],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            role="tab"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
            className={cn(
              '-mb-px border-b-2 px-3 pb-2.5 pt-1 text-sm transition-colors',
              tab === key ? 'border-accent font-medium text-text' : 'border-transparent text-muted hover:text-text',
            )}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="mt-6">{tab === 'users' ? <UsersTab /> : <RolesTab />}</div>
    </div>
  )
}

function useRoles() {
  return useQuery({ queryKey: ['roles'], queryFn: () => api<Role[]>('/roles'), staleTime: 5 * 60_000 })
}

function UsersTab() {
  const can = useCan()
  const { data: me } = useSession()
  const qc = useQueryClient()
  const [q, setQ] = useState('')
  const query = useDeferredValue(q.trim())
  const [role, setRole] = useState('')
  const [status, setStatus] = useState('')
  const [page, setPage] = useState(1)

  const roles = useRoles()
  const list = useQuery({
    queryKey: ['users', { query, role, status, page }],
    queryFn: () =>
      api<Page<User>>('/users', { params: { q: query, role, status, page, page_size: PAGE_SIZE } }),
    placeholderData: keepPreviousData,
  })

  const [formOpen, setFormOpen] = useState(false)
  const [editing, setEditing] = useState<User | null>(null)
  const [pending, setPending] = useState<Pending>(null)
  const [temp, setTemp] = useState<{ password: string; username: string; reset: boolean } | null>(null)
  const [permUser, setPermUser] = useState<User | null>(null)

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['users'] })
    qc.invalidateQueries({ queryKey: ['roles'] })
  }

  const save = useMutation({
    mutationFn: async (v: UserFormValues) => {
      if (editing) {
        const body: Record<string, string> = { full_name: v.full_name, username: v.username, email: v.email }
        if (v.role_id !== editing.role.id) body.role_id = v.role_id
        return { user: await api<User>(`/users/${editing.id}`, { method: 'PATCH', body }), temp: null }
      }
      const r = await api<{ user: User; temporary_password: string }>('/users', {
        method: 'POST',
        body: {
          full_name: v.full_name,
          username: v.username,
          email: v.email,
          role_id: v.role_id,
          temporary_password: v.temporary_password || null,
          active: v.active,
        },
      })
      return { user: r.user, temp: r.temporary_password }
    },
    onSuccess: ({ user, temp: t }) => {
      refresh()
      if (t) setTemp({ password: t, username: user.username, reset: false })
      toast.success(editing ? 'Cambios guardados.' : `Usuario ${user.username} creado.`)
    },
  })

  const canManage = can('users.manage')
  const canPerms = can('users.manage_permissions')
  const data = list.data
  const filtered = Boolean(query || role || status)
  const from = data && data.total ? (data.page - 1) * data.page_size + 1 : 0
  const to = data ? Math.min(data.page * data.page_size, data.total) : 0
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1

  async function runPending() {
    if (!pending) return
    const { kind, user } = pending
    if (kind === 'reset') {
      const r = await api<{ temporary_password: string }>(`/users/${user.id}/reset-password`, { method: 'POST' })
      setTemp({ password: r.temporary_password, username: user.username, reset: true })
    } else if (kind === 'delete') {
      await api(`/users/${user.id}`, { method: 'DELETE' })
      toast.success(`Usuario ${user.username} eliminado.`)
    } else {
      await api(`/users/${user.id}/${kind}`, { method: 'POST' })
      toast.success(kind === 'disable' ? `Cuenta de ${user.username} desactivada.` : `Cuenta de ${user.username} activada.`)
    }
    refresh()
  }

  const confirmCopy: Record<NonNullable<Pending>['kind'], [string, (u: User) => string, string, boolean]> = {
    disable: [
      'Desactivar cuenta',
      (u) => `${u.full_name} no podrá iniciar sesión y se cerrarán sus sesiones abiertas. Podrás reactivarla después.`,
      'Desactivar',
      true,
    ],
    enable: ['Activar cuenta', (u) => `${u.full_name} podrá iniciar sesión de nuevo.`, 'Activar', false],
    reset: [
      'Restablecer contraseña',
      (u) => `Se generará una contraseña temporal para ${u.full_name} y se cerrarán sus sesiones abiertas.`,
      'Restablecer',
      false,
    ],
    delete: [
      'Eliminar usuario',
      (u) =>
        `La cuenta de ${u.full_name} se eliminará de forma definitiva y no podrá recuperarse. Su historial en la auditoría se conserva.`,
      'Eliminar definitivamente',
      true,
    ],
  }

  return (
    <>
      <div className="flex flex-wrap items-end gap-3">
        <label className="relative min-w-56 flex-1">
          <span className="sr-only">Buscar usuarios</span>
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
          <input
            type="search"
            placeholder="Buscar por nombre, usuario o correo"
            value={q}
            onChange={(e) => {
              setQ(e.target.value)
              setPage(1)
            }}
            className={cn(inputClass, 'pl-9')}
          />
        </label>
        <select
          aria-label="Filtrar por rol"
          value={role}
          onChange={(e) => {
            setRole(e.target.value)
            setPage(1)
          }}
          className={cn(controlClass, 'min-w-44 flex-1 sm:flex-none')}
        >
          <option value="">Todos los roles</option>
          {roles.data?.map((r) => (
            <option key={r.code} value={r.code}>
              {r.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Filtrar por estado"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value)
            setPage(1)
          }}
          className={cn(controlClass, 'min-w-36 flex-1 sm:flex-none')}
        >
          <option value="">Todos los estados</option>
          <option value="active">Activos</option>
          <option value="disabled">Desactivados</option>
        </select>
        {canManage && (
          <Button
            onClick={() => {
              setEditing(null)
              setFormOpen(true)
            }}
          >
            <Plus className="size-4" />
            Nuevo usuario
          </Button>
        )}
      </div>

      <div className="relative mt-4 overflow-x-auto rounded-panel border border-line bg-surface">
        <table className="w-full min-w-[720px] text-sm">
          <thead>
            <tr className="border-b border-line text-left text-muted">
              <th className="px-4 py-3 font-medium">Nombre</th>
              <th className="px-4 py-3 font-medium">Correo</th>
              <th className="px-4 py-3 font-medium">Rol</th>
              <th className="px-4 py-3 font-medium">Estado</th>
              <th className="px-4 py-3 font-medium">Último acceso</th>
              <th className="w-12 px-2 py-3">
                <span className="sr-only">Acciones</span>
              </th>
            </tr>
          </thead>
          <tbody className={cn('divide-y divide-line transition-opacity', list.isFetching && 'opacity-70')}>
            {list.isPending &&
              Array.from({ length: 4 }, (_, i) => (
                <tr key={i}>
                  <td colSpan={6} className="px-4 py-4">
                    <div className="h-4 w-2/3 animate-pulse rounded bg-surface-2" />
                  </td>
                </tr>
              ))}
            {list.isError && (
              <tr>
                <td colSpan={6} className="px-4 py-10 text-center text-danger">
                  {list.error.message}{' '}
                  <button className="underline" onClick={() => list.refetch()}>
                    Reintentar
                  </button>
                </td>
              </tr>
            )}
            {data?.items.length === 0 && (
              <tr>
                <td colSpan={6} className="px-4 py-14 text-center">
                  <UserX className="mx-auto size-6 text-muted" aria-hidden />
                  <p className="mt-3 font-medium">
                    {filtered ? 'Ningún usuario coincide con la búsqueda' : 'Todavía no hay usuarios'}
                  </p>
                  <p className="mt-1 text-muted">
                    {filtered ? 'Prueba con otro término o quita los filtros.' : 'Crea el primero con Nuevo usuario.'}
                  </p>
                </td>
              </tr>
            )}
            {data?.items.map((u) => {
              const self = u.id === me?.user.id
              return (
                <tr key={u.id} className="hover:bg-surface-2/60">
                  <td className="max-w-64 px-4 py-3">
                    <p className="truncate font-medium">
                      {u.full_name}
                      {self && <span className="ml-2 text-xs font-normal text-muted">(tú)</span>}
                    </p>
                    <p className="truncate text-xs text-muted">{u.username}</p>
                  </td>
                  <td className="max-w-64 truncate px-4 py-3 text-muted">{u.email}</td>
                  <td className="px-4 py-3">{u.role.name}</td>
                  <td className="px-4 py-3">
                    {u.status === 'active' ? (
                      u.must_change_password ? (
                        <Badge tone="accent">Contraseña temporal</Badge>
                      ) : (
                        <Badge tone="ok">Activo</Badge>
                      )
                    ) : (
                      <Badge>Desactivado</Badge>
                    )}
                  </td>
                  <td className="tabular whitespace-nowrap px-4 py-3 text-muted">
                    {u.last_login_at ? formatDateTime(u.last_login_at) : 'Nunca'}
                  </td>
                  <td className="px-2 py-2 text-right">
                    {canManage && !self && (
                      <Menu.Root>
                        <Menu.Trigger
                          aria-label={`Acciones para ${u.full_name}`}
                          className="grid size-8 place-items-center rounded-control text-muted hover:bg-surface-2 hover:text-text data-[popup-open]:bg-surface-2"
                        >
                          <MoreHorizontal className="size-4" />
                        </Menu.Trigger>
                        <Menu.Portal>
                          <Menu.Positioner align="end" sideOffset={4} className="z-50">
                            <Menu.Popup className="min-w-52 origin-[var(--transform-origin)] rounded-panel border border-line bg-surface p-1 text-sm shadow-float transition-[opacity,transform] duration-150 data-[ending-style]:scale-95 data-[ending-style]:opacity-0 data-[starting-style]:scale-95 data-[starting-style]:opacity-0">
                              <MenuItem
                                onClick={() => {
                                  setEditing(u)
                                  setFormOpen(true)
                                }}
                              >
                                Editar
                              </MenuItem>
                              {canPerms && <MenuItem onClick={() => setPermUser(u)}>Excepciones de permisos</MenuItem>}
                              <MenuItem onClick={() => setPending({ kind: 'reset', user: u })}>Restablecer contraseña</MenuItem>
                              {u.status === 'active' ? (
                                <MenuItem onClick={() => setPending({ kind: 'disable', user: u })}>Desactivar</MenuItem>
                              ) : (
                                <MenuItem onClick={() => setPending({ kind: 'enable', user: u })}>Activar</MenuItem>
                              )}
                              <Menu.Separator className="my-1 h-px bg-line" />
                              <MenuItem danger onClick={() => setPending({ kind: 'delete', user: u })}>
                                Eliminar
                              </MenuItem>
                            </Menu.Popup>
                          </Menu.Positioner>
                        </Menu.Portal>
                      </Menu.Root>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      {data && data.total > 0 && (
        <div className="mt-3 flex items-center justify-between text-sm text-muted">
          <p className="tabular">
            {from}–{to} de {data.total}
          </p>
          <div className="flex items-center gap-1">
            <Button variant="ghost" size="icon" aria-label="Página anterior" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
              <ChevronLeft className="size-4" />
            </Button>
            <span className="tabular px-2">
              {page} / {pages}
            </span>
            <Button variant="ghost" size="icon" aria-label="Página siguiente" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>
              <ChevronRight className="size-4" />
            </Button>
          </div>
        </div>
      )}

      <UserFormDialog
        open={formOpen}
        onOpenChange={setFormOpen}
        user={editing}
        roles={roles.data ?? []}
        canChangeRole={canPerms && editing?.id !== me?.user.id}
        onSubmit={async (v) => {
          await save.mutateAsync(v)
        }}
      />
      <TempPasswordDialog
        value={temp?.password ?? null}
        username={temp?.username ?? ''}
        afterReset={temp?.reset ?? false}
        onClose={() => setTemp(null)}
      />
      {pending && (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setPending(null)}
          title={confirmCopy[pending.kind][0]}
          description={confirmCopy[pending.kind][1](pending.user)}
          confirmLabel={confirmCopy[pending.kind][2]}
          danger={confirmCopy[pending.kind][3]}
          onConfirm={runPending}
        />
      )}
      <UserPermissionsEditor user={permUser} onClose={() => setPermUser(null)} />
    </>
  )
}

function MenuItem({ children, onClick, danger }: { children: string; onClick: () => void; danger?: boolean }) {
  return (
    <Menu.Item
      onClick={onClick}
      className={cn(
        'flex h-8 cursor-default select-none items-center rounded-control px-2.5 outline-none data-[highlighted]:bg-surface-2',
        danger ? 'text-danger' : 'text-text',
      )}
    >
      {children}
    </Menu.Item>
  )
}

function UserPermissionsEditor({ user, onClose }: { user: User | null; onClose: () => void }) {
  const qc = useQueryClient()
  const perms = useQuery({
    queryKey: ['permissions'],
    queryFn: () => api<Permission[]>('/permissions'),
    enabled: user !== null,
    staleTime: Infinity,
  })
  const current = useQuery({
    queryKey: ['users', user?.id, 'permissions'],
    queryFn: () => api<UserPermissions>(`/users/${user!.id}/permissions`),
    enabled: user !== null,
  })
  return (
    <PermissionsDialog
      open={user !== null && current.isSuccess && perms.isSuccess}
      onOpenChange={(o) => !o && onClose()}
      user={user}
      permissions={perms.data ?? []}
      rolePermissions={current.data?.role_permissions ?? []}
      overrides={current.data?.overrides ?? []}
      onSave={async (rows: Override[]) => {
        await api(`/users/${user!.id}/permissions`, { method: 'PUT', body: { overrides: rows } })
        qc.invalidateQueries({ queryKey: ['users', user!.id, 'permissions'] })
        toast.success('Permisos actualizados.')
      }}
    />
  )
}

function RolesTab() {
  const roles = useRoles()
  const perms = useQuery({ queryKey: ['permissions'], queryFn: () => api<Permission[]>('/permissions'), staleTime: Infinity })
  if (roles.isPending || perms.isPending) return <div className="h-40 animate-pulse rounded-panel bg-surface-2" />
  if (roles.isError || perms.isError) return <p className="text-danger">No se pudieron cargar los roles.</p>
  const list = roles.data
  return (
    <>
      <p className="max-w-2xl text-sm text-muted">
        Permisos de cada rol. El servidor los aplica en cada petición; ocultar un botón nunca es la única protección.
        La matriz es la propuesta inicial pendiente de aprobación institucional.
      </p>
      <div className="relative mt-4 overflow-x-auto rounded-panel border border-line bg-surface">
        <table className="w-full min-w-[760px] text-sm">
          <thead>
            <tr className="border-b border-line text-left">
              <th className="sticky left-0 bg-surface px-4 py-3 font-medium text-muted">Permiso</th>
              {list.map((r) => (
                <th key={r.id} className="px-3 py-3 text-center font-medium">
                  {r.name}
                  <span className="tabular block text-xs font-normal text-muted">
                    {r.user_count} {r.user_count === 1 ? 'usuario' : 'usuarios'}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {perms.data.map((p) => (
              <tr key={p.code}>
                <td className="sticky left-0 bg-surface px-4 py-2.5">
                  {p.description}
                  {p.is_sensitive && <span className="ml-2 text-xs text-warn">sensible</span>}
                </td>
                {list.map((r) => {
                  const has = r.permissions.includes(p.code)
                  return (
                    <td key={r.id} className="px-3 py-2.5 text-center">
                      <span className={has ? 'text-accent' : 'text-line-strong'} aria-label={has ? 'Concedido' : 'No concedido'}>
                        {has ? '●' : '○'}
                      </span>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}
