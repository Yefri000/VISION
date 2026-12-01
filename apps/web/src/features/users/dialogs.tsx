import { Check, Copy, Plus, Trash2 } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { Button } from '@/components/ui/Button'
import { Dialog } from '@/components/ui/Dialog'
import { inputClass, SelectField, TextField } from '@/components/ui/Field'
import { ApiError } from '@/lib/api'
import type { Override, Permission, Role, User } from '@/lib/types'

/* ---------- Crear / editar ---------- */

export type UserFormValues = {
  full_name: string
  username: string
  email: string
  role_id: string
  temporary_password: string
  active: boolean
}

export function UserFormDialog({
  open,
  onOpenChange,
  user,
  roles,
  canChangeRole,
  onSubmit,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  user: User | null
  roles: Role[]
  canChangeRole: boolean
  onSubmit: (values: UserFormValues) => Promise<void>
}) {
  const editing = user !== null
  const empty: UserFormValues = { full_name: '', username: '', email: '', role_id: '', temporary_password: '', active: true }
  const [v, setV] = useState<UserFormValues>(empty)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (!open) return
    setErrors({})
    setV(
      user
        ? { full_name: user.full_name, username: user.username, email: user.email, role_id: user.role.id, temporary_password: '', active: user.status === 'active' }
        : empty,
    )
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, user])

  const set = (k: keyof UserFormValues) => (e: { target: { value: string } }) => {
    setV((s) => ({ ...s, [k]: e.target.value }))
    setErrors((er) => ({ ...er, [k]: '' }))
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    const errs: Record<string, string> = {}
    if (v.full_name.trim().length < 2) errs.full_name = 'Escribe el nombre completo.'
    if (!/^[a-zA-Z0-9][a-zA-Z0-9._-]{2,39}$/.test(v.username.trim()))
      errs.username = 'De 3 a 40 caracteres: letras, números, punto, guion o guion bajo.'
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v.email.trim())) errs.email = 'Escribe un correo electrónico válido.'
    if (!v.role_id) errs.role_id = 'Elige un rol.'
    if (!editing && v.temporary_password && v.temporary_password.length < 12)
      errs.temporary_password = 'Debe tener al menos 12 caracteres, o déjala vacía.'
    setErrors(errs)
    if (Object.keys(errs).length) return
    setSaving(true)
    try {
      await onSubmit(v)
      onOpenChange(false)
    } catch (err) {
      if (err instanceof ApiError && err.fieldErrors.length) {
        setErrors(Object.fromEntries(err.fieldErrors.map((f) => [f.field ?? 'form', f.message])))
      } else {
        setErrors({ form: err instanceof Error ? err.message : 'No se pudo guardar.' })
      }
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={editing ? 'Editar usuario' : 'Nuevo usuario'}
      description={editing ? undefined : 'La persona deberá cambiar la contraseña temporal en su primer acceso.'}
    >
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <TextField label="Nombre completo" value={v.full_name} onChange={set('full_name')} error={errors.full_name} autoFocus />
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField
            label="Nombre de usuario"
            value={v.username}
            onChange={set('username')}
            error={errors.username}
            autoCapitalize="none"
            spellCheck={false}
          />
          <SelectField
            label="Rol"
            value={v.role_id}
            onChange={set('role_id')}
            error={errors.role_id}
            disabled={editing && !canChangeRole}
          >
            <option value="" disabled>
              Elegir rol
            </option>
            {roles.map((r) => (
              <option key={r.id} value={r.id}>
                {r.name}
              </option>
            ))}
          </SelectField>
        </div>
        <TextField label="Correo electrónico" type="email" value={v.email} onChange={set('email')} error={errors.email} />
        {!editing && (
          <>
            <TextField
              label="Contraseña temporal"
              type="text"
              autoComplete="off"
              value={v.temporary_password}
              onChange={set('temporary_password')}
              error={errors.temporary_password}
              hint="Déjala vacía para generar una segura automáticamente."
            />
            <label className="flex items-center gap-2.5 text-sm">
              <input
                type="checkbox"
                checked={v.active}
                onChange={(e) => setV((s) => ({ ...s, active: e.target.checked }))}
                className="size-4 accent-[var(--accent)]"
              />
              Cuenta activa desde ahora
            </label>
          </>
        )}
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
            {editing ? 'Guardar cambios' : 'Crear usuario'}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

/* ---------- Contraseña temporal (se muestra una sola vez) ---------- */

export function TempPasswordDialog({
  value,
  username,
  afterReset,
  onClose,
}: {
  value: string | null
  username: string
  afterReset: boolean
  onClose: () => void
}) {
  const [copied, setCopied] = useState(false)
  useEffect(() => setCopied(false), [value])
  return (
    <Dialog
      open={value !== null}
      onOpenChange={(o) => !o && onClose()}
      title="Contraseña temporal"
      description={`Entrégala a ${username} en persona. No se volverá a mostrar.`}
    >
      <div className="flex items-center gap-2 rounded-control border border-line bg-surface-2 p-1.5 pl-4">
        <code className="tabular flex-1 select-all break-all font-medium tracking-wide">{value}</code>
        <Button
          variant="secondary"
          size="sm"
          onClick={async () => {
            await navigator.clipboard.writeText(value ?? '')
            setCopied(true)
          }}
        >
          {copied ? <Check className="size-4" /> : <Copy className="size-4" />}
          {copied ? 'Copiada' : 'Copiar'}
        </Button>
      </div>
      <p className="mt-4 text-sm text-muted">
        Al entrar, VISION le pedirá crear su propia contraseña.
        {afterReset && ' Sus sesiones abiertas ya se cerraron.'}
      </p>
      <div className="mt-6 flex justify-end">
        <Button onClick={onClose}>Listo</Button>
      </div>
    </Dialog>
  )
}

/* ---------- Confirmación de acciones ---------- */

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel,
  danger,
  onConfirm,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  title: string
  description: string
  confirmLabel: string
  danger?: boolean
  onConfirm: () => Promise<void>
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => setError(''), [open])
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={title} description={description}>
      {error && (
        <p role="alert" className="mb-4 text-sm text-danger">
          {error}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={() => onOpenChange(false)}>
          Cancelar
        </Button>
        <Button
          variant={danger ? 'danger' : 'primary'}
          loading={busy}
          onClick={async () => {
            setBusy(true)
            try {
              await onConfirm()
              onOpenChange(false)
            } catch (e) {
              setError(e instanceof Error ? e.message : 'No se pudo completar la acción.')
            } finally {
              setBusy(false)
            }
          }}
        >
          {confirmLabel}
        </Button>
      </div>
    </Dialog>
  )
}

/* ---------- Excepciones de permisos ---------- */

export function PermissionsDialog({
  open,
  onOpenChange,
  user,
  permissions,
  rolePermissions,
  overrides,
  onSave,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  user: User | null
  permissions: Permission[]
  rolePermissions: string[]
  overrides: Override[]
  onSave: (o: Override[]) => Promise<void>
}) {
  const [rows, setRows] = useState<Override[]>([])
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  useEffect(() => {
    if (open) {
      setRows(overrides.map(({ permission, effect, reason }) => ({ permission, effect, reason })))
      setError('')
    }
  }, [open, overrides])

  const used = new Set(rows.map((r) => r.permission))
  const describe = (code: string) => permissions.find((p) => p.code === code)?.description ?? code

  async function save() {
    if (rows.some((r) => !r.permission || r.reason.trim().length < 3)) {
      setError('Cada excepción necesita un permiso y un motivo de al menos 3 caracteres.')
      return
    }
    setSaving(true)
    try {
      await onSave(rows)
      onOpenChange(false)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudieron guardar los permisos.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Excepciones de permisos"
      description={user ? `${user.full_name} tiene los permisos de ${user.role.name}. Aquí puedes conceder o retirar permisos concretos.` : undefined}
      className="w-[min(40rem,calc(100vw-2rem))]"
    >
      <div className="flex flex-col gap-3">
        {rows.length === 0 && <p className="text-sm text-muted">Sin excepciones: usa exactamente los permisos de su rol.</p>}
        {rows.map((r, i) => (
          <div key={i} className="grid gap-2 rounded-control border border-line p-3 sm:grid-cols-[1fr_8rem_auto]">
            <select
              aria-label="Permiso"
              className={inputClass}
              value={r.permission}
              onChange={(e) => setRows((s) => s.map((x, j) => (j === i ? { ...x, permission: e.target.value } : x)))}
            >
              <option value="" disabled>
                Elegir permiso
              </option>
              {permissions
                .filter((p) => p.code === r.permission || !used.has(p.code))
                .map((p) => (
                  <option key={p.code} value={p.code}>
                    {p.description} {rolePermissions.includes(p.code) ? '(incluido en el rol)' : ''}
                  </option>
                ))}
            </select>
            <select
              aria-label="Efecto"
              className={inputClass}
              value={r.effect}
              onChange={(e) =>
                setRows((s) => s.map((x, j) => (j === i ? { ...x, effect: e.target.value as Override['effect'] } : x)))
              }
            >
              <option value="grant">Conceder</option>
              <option value="deny">Retirar</option>
            </select>
            <Button
              variant="ghost"
              size="icon"
              aria-label={`Quitar excepción ${describe(r.permission)}`}
              onClick={() => setRows((s) => s.filter((_, j) => j !== i))}
            >
              <Trash2 className="size-4" />
            </Button>
            <input
              aria-label="Motivo"
              placeholder="Motivo (queda registrado en la auditoría)"
              className={`${inputClass} sm:col-span-3`}
              value={r.reason}
              onChange={(e) => setRows((s) => s.map((x, j) => (j === i ? { ...x, reason: e.target.value } : x)))}
            />
          </div>
        ))}
        <Button
          variant="secondary"
          className="self-start"
          disabled={used.size >= permissions.length}
          onClick={() => setRows((s) => [...s, { permission: '', effect: 'grant', reason: '' }])}
        >
          <Plus className="size-4" />
          Añadir excepción
        </Button>
        {error && (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}
        <div className="mt-2 flex justify-end gap-2">
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            Cancelar
          </Button>
          <Button loading={saving} onClick={save}>
            Guardar permisos
          </Button>
        </div>
      </div>
    </Dialog>
  )
}
