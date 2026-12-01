import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'
import { VisionEye } from '@/brand/eye/VisionEye'
import { Button } from '@/components/ui/Button'
import { TextField } from '@/components/ui/Field'
import { api, ApiError } from '@/lib/api'
import type { Me } from '@/lib/types'
import { useSession, useSetSession } from './session'

export function ChangePasswordPage() {
  const { data: me } = useSession()
  const setSession = useSetSession()
  const navigate = useNavigate()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)
  const forced = me?.must_change_password

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    const errs: Record<string, string> = {}
    if (!current) errs.current_password = 'Escribe tu contraseña actual.'
    if (next.length < 12) errs.new_password = 'Debe tener al menos 12 caracteres.'
    if (next !== confirm) errs.confirm = 'Las contraseñas no coinciden.'
    setErrors(errs)
    if (Object.keys(errs).length) return
    setSaving(true)
    try {
      const updated = await api<Me>('/auth/change-password', {
        method: 'POST',
        body: { current_password: current, new_password: next },
      })
      setSession(updated)
      toast.success('Contraseña cambiada. Las demás sesiones se cerraron.')
      navigate('/', { replace: true })
    } catch (err) {
      if (err instanceof ApiError && err.fieldErrors.length) {
        setErrors(Object.fromEntries(err.fieldErrors.map((f) => [f.field ?? 'form', f.message])))
      } else {
        setErrors({ form: err instanceof Error ? err.message : 'No se pudo cambiar la contraseña.' })
      }
    } finally {
      setSaving(false)
    }
  }

  return (
    <main className="grid min-h-dvh place-items-center px-5 py-8">
      <div className="w-full max-w-[380px]">
        <VisionEye state="guarded" size={112} className="mx-auto" />
        <h1 className="mt-6 text-center text-xl font-semibold">
          {forced ? 'Crea tu contraseña' : 'Cambiar contraseña'}
        </h1>
        <p className="mt-2 text-center text-sm text-muted">
          {forced
            ? 'Estás usando una contraseña temporal. Crea una propia para continuar.'
            : 'Al cambiarla se cerrarán tus sesiones en otros equipos.'}
        </p>
        <form onSubmit={onSubmit} noValidate className="mt-8 flex flex-col gap-4">
          <TextField
            label={forced ? 'Contraseña temporal' : 'Contraseña actual'}
            type="password"
            autoComplete="current-password"
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
            error={errors.current_password}
          />
          <TextField
            label="Nueva contraseña"
            type="password"
            autoComplete="new-password"
            value={next}
            onChange={(e) => setNext(e.target.value)}
            error={errors.new_password}
            hint="Al menos 12 caracteres. Una frase larga es más segura y fácil de recordar."
          />
          <TextField
            label="Repite la nueva contraseña"
            type="password"
            autoComplete="new-password"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            error={errors.confirm}
          />
          {errors.form && (
            <p role="alert" className="text-sm text-danger">
              {errors.form}
            </p>
          )}
          <Button type="submit" size="lg" loading={saving} className="mt-2 w-full">
            Guardar contraseña
          </Button>
          {!forced && (
            <Button variant="ghost" onClick={() => navigate(-1)}>
              Cancelar
            </Button>
          )}
        </form>
      </div>
    </main>
  )
}
