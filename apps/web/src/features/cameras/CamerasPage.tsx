import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Pencil, Plus, Radio } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type PointerEvent as RPointerEvent } from 'react'
import { toast } from 'sonner'
import { PageHeader, Panel } from '@/components/common'
import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Dialog } from '@/components/ui/Dialog'
import { SelectField, TextField } from '@/components/ui/Field'
import { useCan } from '@/features/auth/session'
import { DeleteButton } from '@/features/residents/ResidentsPage'
import { ConfirmDialog } from '@/features/users/dialogs'
import { api, ApiError } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import { CAMERA_KIND, CAMERA_STATUS } from '@/lib/labels'
import { useLiveInvalidation } from '@/lib/live'
import type { AccessPoint, Camera, CrossingLine } from '@/lib/types2'

const STATUS_TONE: Record<string, 'ok' | 'danger' | 'neutral'> = { online: 'ok', offline: 'danger', degraded: 'danger', disabled: 'neutral', unknown: 'neutral' }

export function CamerasPage() {
  useLiveInvalidation()
  const can = useCan()
  const qc = useQueryClient()
  const points = useQuery({ queryKey: ['access-points'], queryFn: () => api<AccessPoint[]>('/access-points') })
  const cams = useQuery({ queryKey: ['cameras'], queryFn: () => api<Camera[]>('/cameras'), refetchInterval: 15_000 })
  const [pointForm, setPointForm] = useState<AccessPoint | 'new' | null>(null)
  const [camForm, setCamForm] = useState<Camera | 'new' | null>(null)
  const [testing, setTesting] = useState('')
  const [removing, setRemoving] = useState<{ kind: 'point' | 'camera'; id: string; name: string } | null>(null)
  const manage = can('cameras.manage')
  const refresh = () => ['access-points', 'cameras', 'access-point-options'].forEach((k) => qc.invalidateQueries({ queryKey: [k] }))

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        title="Cámaras"
        description="Puntos de acceso y cámaras. Cada cámara registra al cruzar su línea virtual o al detectar el rostro, según su modo."
        actions={manage && (
          <>
            <Button variant="secondary" onClick={() => setPointForm('new')}><Plus className="size-4" />Punto de acceso</Button>
            <Button onClick={() => setCamForm('new')} disabled={!points.data?.length}><Plus className="size-4" />Nueva cámara</Button>
          </>
        )}
      />
      <Panel title="Puntos de acceso">
        {points.data?.length === 0 && <p className="px-5 py-8 text-center text-sm text-muted">Crea primero un punto de acceso (por ejemplo, la puerta principal) y luego asígnale cámaras.</p>}
        <ul className="divide-y divide-line">
          {points.data?.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm">
              <span className="font-medium">{p.name}</span>
              <span className="text-muted">{p.code}{p.location ? `, ${p.location}` : ''}</span>
              {!p.is_active && <Badge>Inactivo</Badge>}
              <span className="tabular ml-auto text-muted">{p.cameras} {p.cameras === 1 ? 'cámara' : 'cámaras'}</span>
              {manage && <Button variant="ghost" size="icon" aria-label={`Editar ${p.name}`} onClick={() => setPointForm(p)}><Pencil className="size-3.5" /></Button>}
            </li>
          ))}
        </ul>
      </Panel>

      <h2 className="mb-3 mt-8 font-semibold">Cámaras</h2>
      {cams.data?.length === 0 && <p className="rounded-panel border border-dashed border-line-strong px-5 py-10 text-center text-sm text-muted">Sin cámaras. Para probar sin cámara física, registra una cámara USB (la del equipo servidor) o un video de prueba.</p>}
      <div className="grid gap-4 md:grid-cols-2">
        {cams.data?.map((c) => (
          <article key={c.id} className="overflow-hidden rounded-panel border border-line bg-surface">
            <div className="flex items-start justify-between gap-3 px-5 py-4">
              <div className="min-w-0">
                <h3 className="truncate font-medium">{c.name}</h3>
                <p className="truncate text-sm text-muted">{c.access_point_name}. {CAMERA_KIND[c.kind]}: {c.source_display}</p>
              </div>
              <Badge tone={STATUS_TONE[c.status]}>{CAMERA_STATUS[c.status]}</Badge>
            </div>
            <dl className="grid grid-cols-2 gap-3 border-t border-line px-5 py-3 text-sm">
              <div><dt className="text-muted">Última imagen</dt><dd className="tabular">{formatDateTime(c.last_seen_at)}</dd></div>
              <div><dt className="text-muted">Procesamiento</dt><dd className="tabular">{c.processing_fps} fotogramas/s</dd></div>
              <div><dt className="text-muted">Registro</dt><dd>{c.trigger_mode === 'detection' ? 'Al detectar el rostro' : 'Al cruzar la línea'}</dd></div>
              {c.last_error && c.status !== 'online' && <div className="col-span-2"><dt className="text-muted">Último error</dt><dd className="text-danger">{c.last_error}</dd></div>}
            </dl>
            {manage && (
              <div className="flex justify-end gap-2 border-t border-line px-4 py-2.5">
                <Button variant="ghost" size="sm" loading={testing === c.id} onClick={async () => {
                  setTesting(c.id)
                  try {
                    const r = await api<{ ok: boolean; message: string }>(`/cameras/${c.id}/test`, { method: 'POST' })
                    if (r.ok) toast.success(r.message)
                    else toast.error(r.message)
                  } finally { setTesting('') }
                }}><Radio className="size-4" />Verificar conexión</Button>
                <Button variant="secondary" size="sm" onClick={() => setCamForm(c)}>Configurar</Button>
              </div>
            )}
          </article>
        ))}
      </div>
      <PointDialog value={pointForm} onClose={() => setPointForm(null)} onSaved={refresh}
        onDelete={(p) => { setPointForm(null); setRemoving({ kind: 'point', id: p.id, name: p.name }) }} />
      <CameraDialog value={camForm} points={points.data ?? []} onClose={() => setCamForm(null)} onSaved={refresh}
        onDelete={(c) => { setCamForm(null); setRemoving({ kind: 'camera', id: c.id, name: c.name }) }} />
      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(o) => !o && setRemoving(null)}
        title={removing?.kind === 'point' ? `Eliminar el punto ${removing.name}` : `Eliminar la cámara ${removing?.name ?? ''}`}
        description={removing?.kind === 'point'
          ? 'Solo se puede eliminar un punto sin cámaras ni movimientos registrados. Si tiene historial, desactívalo. No se puede deshacer.'
          : 'El servicio de visión deja de usarla en unos segundos. Sus eventos, movimientos y alertas anteriores se conservan. No se puede deshacer.'}
        confirmLabel="Eliminar"
        danger
        onConfirm={async () => {
          if (!removing) return
          await api(removing.kind === 'point' ? `/access-points/${removing.id}` : `/cameras/${removing.id}`, { method: 'DELETE' })
          toast.success(removing.kind === 'point' ? 'Punto de acceso eliminado.' : 'Cámara eliminada.')
          refresh()
        }}
      />
    </div>
  )
}

function fieldErrors(err: unknown) {
  if (err instanceof ApiError && err.fieldErrors.length) return Object.fromEntries(err.fieldErrors.map((f) => [f.field ?? 'form', f.message]))
  return { form: err instanceof Error ? err.message : 'No se pudo guardar.' }
}

function PointDialog({ value, onClose, onSaved, onDelete }: { value: AccessPoint | 'new' | null; onClose: () => void; onSaved: () => void; onDelete: (p: AccessPoint) => void }) {
  const p = value && value !== 'new' ? value : null
  const blank = { code: '', name: '', location: '', type: 'pedestrian', is_active: true, dedupe_seconds: '' as string | number }
  const [v, setV] = useState(blank)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (value !== null) {
      setErrors({})
      setV(p ? { code: p.code, name: p.name, location: p.location, type: p.type, is_active: p.is_active, dedupe_seconds: p.dedupe_seconds ?? '' } : blank)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value])
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!v.code.trim() || v.name.trim().length < 2) return setErrors({ code: v.code.trim() ? '' : 'Escribe un código.', name: v.name.trim().length < 2 ? 'Escribe el nombre.' : '' })
    setBusy(true)
    try {
      await api(p ? `/access-points/${p.id}` : '/access-points', { method: p ? 'PATCH' : 'POST', body: { ...v, dedupe_seconds: v.dedupe_seconds === '' ? null : Number(v.dedupe_seconds) } })
      toast.success(p ? 'Punto actualizado.' : 'Punto de acceso creado.')
      onSaved()
      onClose()
    } catch (err) { setErrors(fieldErrors(err)) } finally { setBusy(false) }
  }
  return (
    <Dialog open={value !== null} onOpenChange={(o) => !o && onClose()} title={p ? 'Editar punto de acceso' : 'Nuevo punto de acceso'}>
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <div className="grid gap-4 sm:grid-cols-[8rem_1fr]">
          <TextField label="Código" value={v.code} onChange={(e) => setV({ ...v, code: e.target.value })} error={errors.code} autoFocus />
          <TextField label="Nombre" value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} error={errors.name} placeholder="Puerta principal" />
        </div>
        <TextField label="Ubicación" value={v.location} onChange={(e) => setV({ ...v, location: e.target.value })} hint="Opcional" />
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField label="Tipo" value={v.type} onChange={(e) => setV({ ...v, type: e.target.value })}>
            <option value="pedestrian">Peatonal</option>
            <option value="vehicular">Vehicular</option>
          </SelectField>
          <TextField label="Intervalo antiduplicado (s)" type="number" min={5} max={3600} value={v.dedupe_seconds} onChange={(e) => setV({ ...v, dedupe_seconds: e.target.value })} error={errors.dedupe_seconds} hint="Vacío: valor general" />
        </div>
        <label className="flex items-center gap-2.5 text-sm"><input type="checkbox" checked={v.is_active} onChange={(e) => setV({ ...v, is_active: e.target.checked })} className="size-4 accent-[var(--accent)]" />Punto activo</label>
        {errors.form && <p role="alert" className="text-sm text-danger">{errors.form}</p>}
        <div className="flex justify-end gap-2">{p && <DeleteButton onClick={() => onDelete(p)} />}<Button variant="secondary" onClick={onClose}>Cancelar</Button><Button type="submit" loading={busy}>{p ? 'Guardar' : 'Crear punto'}</Button></div>
      </form>
    </Dialog>
  )
}

function CameraDialog({ value, points, onClose, onSaved, onDelete }: { value: Camera | 'new' | null; points: AccessPoint[]; onClose: () => void; onSaved: () => void; onDelete: (c: Camera) => void }) {
  const c = value && value !== 'new' ? value : null
  const defLine: CrossingLine = { a: [0, 0.55], b: [1, 0.55], entry: 'right' }
  const blank = { name: '', access_point_id: points[0]?.id ?? '', kind: 'usb', source: '', location: '', processing_fps: 8, trigger_mode: 'line' as Camera['trigger_mode'], is_enabled: true, crossing_line: defLine }
  const [v, setV] = useState(blank)
  const [errors, setErrors] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (value !== null) {
      setErrors({})
      setV(c ? { name: c.name, access_point_id: c.access_point_id, kind: c.kind, source: '', location: c.location, processing_fps: c.processing_fps, trigger_mode: c.trigger_mode, is_enabled: c.is_enabled, crossing_line: c.crossing_line } : blank)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value])
  const sourceHint = { usb: 'Número de la cámara conectada al servidor: 0 para la primera.', rtsp: 'Ej.: rtsp://usuario:clave@192.168.10.20:554/stream1. Se guarda cifrada.', file: 'Ruta de un video en el servidor (cámara virtual para pruebas).' }[v.kind]
  async function submit(e: FormEvent) {
    e.preventDefault()
    const errs: Record<string, string> = {}
    if (v.name.trim().length < 2) errs.name = 'Escribe un nombre.'
    if (!c && !v.source.trim()) errs.source = 'Indica la dirección de transmisión.'
    setErrors(errs)
    if (Object.keys(errs).length) return
    setBusy(true)
    try {
      await api(c ? `/cameras/${c.id}` : '/cameras', { method: c ? 'PATCH' : 'POST', body: { ...v, source: v.source.trim() || null } })
      toast.success(c ? 'Cámara actualizada. El servicio de visión aplica el cambio en unos segundos.' : 'Cámara registrada.')
      onSaved()
      onClose()
    } catch (err) { setErrors(fieldErrors(err)) } finally { setBusy(false) }
  }
  return (
    <Dialog open={value !== null} onOpenChange={(o) => !o && onClose()} title={c ? `Configurar ${c.name}` : 'Nueva cámara'} className="w-[min(46rem,calc(100vw-2rem))]">
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Nombre" value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} error={errors.name} autoFocus />
          <SelectField label="Punto de acceso" value={v.access_point_id} onChange={(e) => setV({ ...v, access_point_id: e.target.value })} error={errors.access_point_id}>
            {points.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </SelectField>
        </div>
        <div className="grid gap-4 sm:grid-cols-[12rem_1fr]">
          <SelectField label="Tipo" value={v.kind} onChange={(e) => setV({ ...v, kind: e.target.value })}>
            {Object.entries(CAMERA_KIND).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </SelectField>
          <TextField label="Dirección de transmisión" value={v.source} onChange={(e) => setV({ ...v, source: e.target.value })} error={errors.source} autoComplete="off"
            hint={c ? `Actual: ${c.source_display}. Déjala vacía para no cambiarla.` : sourceHint} />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Ubicación" value={v.location} onChange={(e) => setV({ ...v, location: e.target.value })} hint="Opcional" />
          <TextField label="Fotogramas procesados por segundo" type="number" min={1} max={30} value={v.processing_fps} onChange={(e) => setV({ ...v, processing_fps: Number(e.target.value) })} hint="Más fotogramas, más precisión y más carga." />
        </div>
        <SelectField
          label="Modo de registro"
          value={v.trigger_mode}
          onChange={(e) => setV({ ...v, trigger_mode: e.target.value as Camera['trigger_mode'] })}
          hint={v.trigger_mode === 'detection'
            ? 'Registra una entrada en cuanto reconoce el rostro. Para una cámara de escritorio o de mostrador.'
            : 'Registra entrada o salida cuando la persona cruza la línea virtual. Para cámaras de puerta o pasillo.'}
        >
          <option value="line">Al cruzar la línea virtual</option>
          <option value="detection">Al detectar el rostro</option>
        </SelectField>
        {v.trigger_mode === 'line' && (
          <LineEditor cameraId={c?.id ?? null} value={v.crossing_line} onChange={(l) => setV({ ...v, crossing_line: l })} />
        )}
        <label className="flex items-center gap-2.5 text-sm"><input type="checkbox" checked={v.is_enabled} onChange={(e) => setV({ ...v, is_enabled: e.target.checked })} className="size-4 accent-[var(--accent)]" />Cámara activa</label>
        {errors.form && <p role="alert" className="text-sm text-danger">{errors.form}</p>}
        <div className="flex justify-end gap-2">{c && <DeleteButton onClick={() => onDelete(c)} />}<Button variant="secondary" onClick={onClose}>Cancelar</Button><Button type="submit" loading={busy}>{c ? 'Guardar configuración' : 'Registrar cámara'}</Button></div>
      </form>
    </Dialog>
  )
}

/** Editor de la línea virtual sobre la última imagen de la cámara: se arrastran los dos extremos. */
function LineEditor({ cameraId, value, onChange }: { cameraId: string | null; value: CrossingLine; onChange: (l: CrossingLine) => void }) {
  const box = useRef<HTMLDivElement>(null)
  const [drag, setDrag] = useState<'a' | 'b' | null>(null)
  const [snapOk, setSnapOk] = useState(true)
  const [nonce] = useState(() => Date.now())
  const move = (e: RPointerEvent) => {
    if (!drag || !box.current) return
    const r = box.current.getBoundingClientRect()
    const x = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width))
    const y = Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))
    onChange({ ...value, [drag]: [Number(x.toFixed(3)), Number(y.toFixed(3))] })
  }
  const [ax, ay] = value.a
  const [bx, by] = value.b
  // Flecha que indica el lado de entrada (perpendicular a la línea).
  const mx = (ax + bx) / 2, my = (ay + by) / 2
  const dx = bx - ax, dy = by - ay
  const len = Math.hypot(dx, dy) || 1
  const sign = value.entry === 'right' ? 1 : -1
  const nx = (-dy / len) * 0.12 * sign, ny = (dx / len) * 0.12 * sign
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="text-sm font-medium">Línea virtual de cruce</legend>
      <p className="text-xs text-muted">Arrastra los extremos para colocarla donde las personas pasan. La flecha apunta hacia adentro de la institución.</p>
      <div
        ref={box}
        className="relative aspect-video w-full touch-none select-none overflow-hidden rounded-panel border border-line bg-[#05070f]"
        onPointerMove={move}
        onPointerUp={() => setDrag(null)}
        onPointerLeave={() => setDrag(null)}
      >
        {cameraId && snapOk ? (
          <img src={`/api/cameras/${cameraId}/snapshot?t=${nonce}`} alt="Última imagen de la cámara" className="absolute inset-0 size-full object-cover" onError={() => setSnapOk(false)} draggable={false} />
        ) : (
          <p className="absolute inset-0 grid place-items-center px-6 text-center text-xs text-white/60">
            {cameraId ? 'Aún no hay imagen: inicia el servicio de visión y vuelve a abrir esta ventana.' : 'La imagen aparece cuando la cámara esté registrada y transmitiendo.'}
          </p>
        )}
        <svg viewBox="0 0 1 1" preserveAspectRatio="none" className="absolute inset-0 size-full">
          <line x1={ax} y1={ay} x2={bx} y2={by} stroke="#ffa028" strokeWidth={0.008} />
          <line x1={mx} y1={my} x2={mx + nx} y2={my + ny} stroke="#3b7bff" strokeWidth={0.008} />
        </svg>
        <span className="pointer-events-none absolute -translate-x-1/2 -translate-y-1/2 rounded-full bg-[#3b7bff] px-2 py-0.5 text-xs font-medium text-white" style={{ left: `${(mx + nx * 1.6) * 100}%`, top: `${(my + ny * 1.6) * 100}%` }}>Adentro</span>
        {(['a', 'b'] as const).map((k) => (
          <button
            type="button"
            key={k}
            aria-label={`Extremo ${k.toUpperCase()} de la línea`}
            onPointerDown={(e) => { e.preventDefault(); setDrag(k) }}
            className="absolute size-5 -translate-x-1/2 -translate-y-1/2 cursor-grab rounded-full border-2 border-white bg-[#ffa028] shadow active:cursor-grabbing"
            style={{ left: `${value[k][0] * 100}%`, top: `${value[k][1] * 100}%` }}
          />
        ))}
      </div>
      <Button variant="secondary" size="sm" className="self-start" onClick={() => onChange({ ...value, entry: value.entry === 'right' ? 'left' : 'right' })}>
        Invertir sentido de entrada
      </Button>
    </fieldset>
  )
}
