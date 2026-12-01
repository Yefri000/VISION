import { useQuery } from '@tanstack/react-query'
import { Camera, Cctv, Upload } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useCan } from '@/features/auth/session'
import type { Camera as Cam } from '@/lib/types2'
import { Button } from '@/components/ui/Button'
import { Dialog } from '@/components/ui/Dialog'
import { api } from '@/lib/api'

/**
 * Captura de fotografía de referencia desde la cámara del equipo o desde un archivo.
 * La imagen se envía al servidor, que valida que haya exactamente un rostro de calidad suficiente.
 */
export function PhotoCapture({
  open,
  onOpenChange,
  onSubmit,
  onCamera,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  onSubmit: (file: Blob) => Promise<void>
  /** Si se indica, permite tomar la foto de una cámara de VISION (se procesa en el servidor). */
  onCamera?: (cameraId: string) => Promise<void>
}) {
  const can = useCan()
  const [mode, setMode] = useState<'device' | 'vision'>('device')
  const [camId, setCamId] = useState('')
  const [tick, setTick] = useState(0)
  const cams = useQuery({
    queryKey: ['cameras'],
    queryFn: () => api<Cam[]>('/cameras'),
    enabled: open && Boolean(onCamera) && can('cameras.view'),
  })
  const online = (cams.data ?? []).filter((c) => c.status === 'online')
  useEffect(() => {
    if (mode !== 'vision' || !open) return
    const t = window.setInterval(() => setTick((n) => n + 1), 1500)
    return () => window.clearInterval(t)
  }, [mode, open])
  useEffect(() => {
    if (!camId && online[0]) setCamId(online[0].id)
  }, [online, camId])
  const video = useRef<HTMLVideoElement>(null)
  const stream = useRef<MediaStream | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const [camError, setCamError] = useState('')
  const [preview, setPreview] = useState<{ blob: Blob; url: string } | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  function stop() {
    stream.current?.getTracks().forEach((t) => t.stop())
    stream.current = null
  }

  useEffect(() => {
    if (!open || preview || mode !== 'device') return
    let cancelled = false
    setCamError('')
    if (!navigator.mediaDevices?.getUserMedia) {
      setCamError('Este navegador no permite usar la cámara aquí. Usa HTTPS o sube un archivo.')
      return
    }
    navigator.mediaDevices
      .getUserMedia({ video: { width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false })
      .then((s) => {
        if (cancelled) return s.getTracks().forEach((t) => t.stop())
        stream.current = s
        if (video.current) video.current.srcObject = s
      })
      .catch(() => setCamError('No se pudo usar la cámara. Revisa el permiso del navegador o sube un archivo.'))
    return () => {
      cancelled = true
      stop()
    }
  }, [open, preview, mode])

  useEffect(() => {
    if (!open) {
      stop()
      setPreview(null)
      setError('')
      setMode('device')
    }
  }, [open])

  function capture() {
    const v = video.current
    if (!v || !v.videoWidth) return
    const canvas = document.createElement('canvas')
    canvas.width = v.videoWidth
    canvas.height = v.videoHeight
    canvas.getContext('2d')!.drawImage(v, 0, 0)
    canvas.toBlob((b) => b && setPreview({ blob: b, url: URL.createObjectURL(b) }), 'image/jpeg', 0.92)
    stop()
  }

  async function send() {
    if (!preview) return
    setBusy(true)
    setError('')
    try {
      await onSubmit(preview.blob)
      onOpenChange(false)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'No se pudo guardar la fotografía.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Fotografía de referencia"
      description="Rostro de frente, sin lentes oscuros ni gorra, con buena luz y una sola persona en la imagen."
      className="w-[min(40rem,calc(100vw-2rem))]"
    >
      {onCamera && can('cameras.view') && (
        <div role="tablist" aria-label="Origen de la foto" className="mb-3 flex gap-1 rounded-control bg-surface-2 p-1 text-sm">
          {([['device', 'Cámara de este equipo'], ['vision', 'Cámara de VISION']] as const).map(([k, l]) => (
            <button key={k} role="tab" aria-selected={mode === k} onClick={() => { setMode(k); setPreview(null); setError('') }}
              className={`flex-1 rounded-[5px] px-3 py-1.5 ${mode === k ? 'bg-surface font-medium text-text shadow-sm' : 'text-muted hover:text-text'}`}>
              {l}
            </button>
          ))}
        </div>
      )}
      {mode === 'vision' ? (
        <div className="flex flex-col gap-3">
          {online.length === 0 ? (
            <p className="grid aspect-video place-items-center rounded-panel border border-line bg-[#05070f] p-6 text-center text-sm text-white/70">
              No hay cámaras de VISION transmitiendo ahora.
            </p>
          ) : (
            <>
              <select aria-label="Cámara" value={camId} onChange={(e) => setCamId(e.target.value)} className="h-10 rounded-control border border-line-strong bg-surface px-3 text-sm">
                {online.map((c) => <option key={c.id} value={c.id}>{c.name}, {c.access_point_name}</option>)}
              </select>
              <img src={`/api/cameras/${camId}/snapshot?t=${tick}`} alt="Imagen actual de la cámara" className="aspect-video w-full rounded-panel border border-line bg-[#05070f] object-contain" />
            </>
          )}
          {error && <p role="alert" className="text-sm text-danger">{error}</p>}
          <div className="flex justify-end">
            <Button disabled={!camId || online.length === 0} loading={busy} onClick={async () => {
              setBusy(true)
              setError('')
              try {
                await onCamera!(camId)
                onOpenChange(false)
              } catch (e) {
                setError(e instanceof Error ? e.message : 'No se pudo tomar la foto.')
              } finally {
                setBusy(false)
              }
            }}>
              <Cctv className="size-4" />
              Usar la imagen actual
            </Button>
          </div>
        </div>
      ) : (<>
      <div className="overflow-hidden rounded-panel border border-line bg-[#05070f]">
        {preview ? (
          <img src={preview.url} alt="Vista previa de la fotografía" className="aspect-video w-full object-contain" />
        ) : camError ? (
          <p className="grid aspect-video place-items-center p-6 text-center text-sm text-white/70">{camError}</p>
        ) : (
          <video ref={video} autoPlay playsInline muted className="aspect-video w-full -scale-x-100 object-cover" />
        )}
      </div>
      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}
      <input
        ref={fileInput}
        type="file"
        accept="image/jpeg,image/png"
        className="hidden"
        onChange={(e) => {
          const f = e.target.files?.[0]
          if (f) {
            stop()
            setPreview({ blob: f, url: URL.createObjectURL(f) })
          }
          e.target.value = ''
        }}
      />
      <div className="mt-5 flex flex-wrap justify-between gap-2">
        <Button variant="ghost" onClick={() => fileInput.current?.click()}>
          <Upload className="size-4" />
          Subir archivo
        </Button>
        <div className="flex gap-2">
          {preview ? (
            <>
              <Button variant="secondary" onClick={() => setPreview(null)}>
                Repetir
              </Button>
              <Button loading={busy} onClick={send}>
                Guardar como referencia
              </Button>
            </>
          ) : (
            <Button onClick={capture} disabled={Boolean(camError)}>
              <Camera className="size-4" />
              Tomar foto
            </Button>
          )}
        </div>
      </div>
      </>)}
    </Dialog>
  )
}

export function uploadPhoto(path: string, blob: Blob) {
  const fd = new FormData()
  fd.append('file', blob, 'foto.jpg')
  return api(path, { method: 'POST', body: fd })
}
