import { Eye, EyeOff } from 'lucide-react'
import { motion, useReducedMotion } from 'motion/react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { VisionEye, type EyeState } from '@/brand/eye/VisionEye'
import { Wordmark } from '@/brand/Wordmark'
import { Button } from '@/components/ui/Button'
import { TextField } from '@/components/ui/Field'
import { ThemeToggle } from '@/components/ThemeToggle'
import { api, ApiError } from '@/lib/api'
import { solveChallenge, type Challenge } from '@/lib/pow'
import type { Me } from '@/lib/types'
import { rememberedUser, useSetSession } from './session'

type Phase = 'idle' | 'verifying' | 'success' | 'error' | 'locked'
type Focus = 'identifier' | 'password' | null

export function LoginPage() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const setSession = useSetSession()
  const reduced = useReducedMotion()

  const [identifier, setIdentifier] = useState(() => rememberedUser.get())
  const [password, setPassword] = useState('')
  const [remember, setRemember] = useState(() => rememberedUser.get() !== '')
  const [showPassword, setShowPassword] = useState(false)
  const [focus, setFocus] = useState<Focus>(null)
  const [phase, setPhase] = useState<Phase>('idle')
  const [message, setMessage] = useState('')
  const [fieldErrors, setFieldErrors] = useState<{ identifier?: string; password?: string }>({})
  const [lock, setLock] = useState<{ until: number; total: number } | null>(null)
  const [now, setNow] = useState(() => Date.now())

  const idRef = useRef<HTMLInputElement>(null)
  const pwRef = useRef<HTMLInputElement>(null)
  const [lookAt, setLookAt] = useState<{ x: number; y: number } | null>(null)

  // Cuenta regresiva del bloqueo. El servidor sigue siendo la autoridad: si se reintenta antes, responde 429.
  useEffect(() => {
    if (!lock) return
    const t = window.setInterval(() => {
      const n = Date.now()
      setNow(n)
      if (n >= lock.until) {
        setLock(null)
        setPhase('idle')
        setMessage('')
        window.setTimeout(() => pwRef.current?.focus(), 0)
      }
    }, 200)
    return () => window.clearInterval(t)
  }, [lock])

  // Tras un rechazo, el ojo vuelve a reposo; el mensaje se mantiene hasta que el usuario escriba.
  useEffect(() => {
    if (phase !== 'error') return
    const t = window.setTimeout(() => setPhase('idle'), 1200)
    return () => window.clearTimeout(t)
  }, [phase])

  const secondsLeft = lock ? Math.max(0, Math.ceil((lock.until - now) / 1000)) : 0
  const busy = phase === 'verifying' || phase === 'success'
  const locked = phase === 'locked' && lock !== null

  const eyeState: EyeState =
    phase === 'verifying'
      ? 'verifying'
      : phase === 'success'
        ? 'success'
        : phase === 'error'
          ? 'error'
          : locked
            ? 'locked'
            : focus === 'password'
              ? showPassword
                ? 'open'
                : 'guarded'
              : focus === 'identifier'
                ? 'attentive'
                : 'neutral'

  function lookAtField(el: HTMLElement | null) {
    if (!el) return
    const r = el.getBoundingClientRect()
    setLookAt({ x: r.left + r.width * 0.3, y: r.top + r.height / 2 })
  }

  function validate() {
    const errs: typeof fieldErrors = {}
    if (!identifier.trim()) errs.identifier = 'Escribe tu usuario o correo.'
    if (!password) errs.password = 'Escribe tu contraseña.'
    setFieldErrors(errs)
    if (errs.identifier) idRef.current?.focus()
    else if (errs.password) pwRef.current?.focus()
    return !errs.identifier && !errs.password
  }

  async function attempt(challenge?: { token: string; nonce: string }): Promise<Me> {
    return api<Me>('/auth/login', {
      method: 'POST',
      body: {
        identifier,
        password,
        challenge_token: challenge?.token,
        challenge_nonce: challenge?.nonce,
      },
    })
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (busy || locked || !validate()) return
    setPhase('verifying')
    setMessage('Verificando credenciales…')
    const started = performance.now()
    try {
      let me: Me
      try {
        me = await attempt()
      } catch (err) {
        if (!(err instanceof ApiError) || err.code !== 'challenge_required') throw err
        setMessage('Comprobando que la solicitud no es automatizada…')
        const ch = await api<Challenge>('/auth/challenge')
        me = await attempt({ token: ch.token, nonce: await solveChallenge(ch) })
      }
      // El escaneo se ve al menos un instante para que el cambio de estado sea legible.
      await new Promise((r) => setTimeout(r, Math.max(0, 450 - (performance.now() - started))))
      rememberedUser.set(remember ? identifier.trim() : null)
      setPhase('success')
      setMessage('Acceso concedido.')
      window.setTimeout(
        () => {
          setSession(me)
          const next = params.get('next')
          const safeNext = next && next.startsWith('/') && !next.startsWith('//') ? next : '/'
          navigate(me.must_change_password ? '/cambiar-contrasena' : safeNext, { replace: true })
        },
        reduced ? 150 : 650,
      )
    } catch (err) {
      await new Promise((r) => setTimeout(r, Math.max(0, 350 - (performance.now() - started))))
      if (err instanceof ApiError && err.status === 429) {
        const secs = Number(err.body.retry_after) || 30
        setLock({ until: Date.now() + secs * 1000, total: secs })
        setNow(Date.now())
        setPhase('locked')
        setMessage('Demasiados intentos fallidos.')
        setPassword('')
        return
      }
      setPhase('error')
      if (err instanceof ApiError && err.code === 'invalid_credentials') {
        const left = Number(err.body.attempts_remaining)
        setMessage(
          left === 1
            ? 'Usuario o contraseña incorrectos. Te queda 1 intento antes de una pausa de 30 segundos.'
            : 'Usuario o contraseña incorrectos.',
        )
        setPassword('')
        pwRef.current?.focus()
      } else {
        setMessage(err instanceof Error ? err.message : 'No se pudo iniciar sesión.')
      }
    }
  }

  const enter = (delay: number) =>
    reduced
      ? {}
      : {
          initial: { opacity: 0, y: 6 },
          animate: { opacity: 1, y: 0 },
          transition: { duration: 0.42, delay, ease: [0.22, 1, 0.36, 1] as const },
        }

  const statusTone = phase === 'success' ? 'text-ok' : phase === 'error' || locked ? 'text-danger' : 'text-muted'

  return (
    <main className="relative grid min-h-dvh place-items-center overflow-hidden px-5 py-8">
      <DotField />
      <div className="absolute right-4 top-4">
        <ThemeToggle />
      </div>

      <div className="relative w-full max-w-[360px]">
        <div className="flex flex-col items-center text-center">
          <VisionEye
            state={eyeState}
            lookAt={lookAt}
            lockRemaining={lock ? (lock.until - now) / 1000 / lock.total : 1}
            className="w-28 sm:w-40"
            size={160}
          />
          <motion.div {...enter(0.25)} className="mt-5">
            <Wordmark className="mx-auto h-5 text-text" />
            <p className="mt-2.5 text-sm text-muted">Control de acceso de la Escuela Militar de Ingeniería</p>
          </motion.div>
        </div>

        <form onSubmit={onSubmit} noValidate className="mt-9 flex flex-col gap-4" aria-describedby="login-status">
          <motion.div {...enter(0.4)}>
            <TextField
              ref={idRef}
              label="Usuario o correo"
              name="username"
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              value={identifier}
              error={fieldErrors.identifier}
              readOnly={busy}
              disabled={locked}
              onChange={(e) => {
                setIdentifier(e.target.value)
                setFieldErrors((f) => ({ ...f, identifier: undefined }))
                if (phase === 'idle') setMessage('')
              }}
              onFocus={(e) => {
                setFocus('identifier')
                lookAtField(e.currentTarget)
              }}
              onBlur={() => setFocus((f) => (f === 'identifier' ? null : f))}
            />
          </motion.div>

          <motion.div {...enter(0.45)}>
            <TextField
              ref={pwRef}
              label="Contraseña"
              name="password"
              type={showPassword ? 'text' : 'password'}
              autoComplete="current-password"
              value={password}
              error={fieldErrors.password}
              readOnly={busy}
              disabled={locked}
              onChange={(e) => {
                setPassword(e.target.value)
                setFieldErrors((f) => ({ ...f, password: undefined }))
                if (phase === 'idle') setMessage('')
              }}
              onFocus={() => setFocus('password')}
              onBlur={() => setFocus((f) => (f === 'password' ? null : f))}
              trailing={
                <button
                  type="button"
                  aria-label={showPassword ? 'Ocultar contraseña' : 'Mostrar contraseña'}
                  aria-pressed={showPassword}
                  disabled={locked}
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => {
                    setShowPassword((v) => !v)
                    setFocus('password')
                    pwRef.current?.focus()
                  }}
                  className="grid size-8 place-items-center rounded-control text-muted transition-colors hover:bg-surface-2 hover:text-text"
                >
                  {showPassword ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
                </button>
              }
            />
          </motion.div>

          <motion.label {...enter(0.5)} className="flex cursor-pointer items-center gap-2.5 text-sm text-muted">
            <input
              type="checkbox"
              checked={remember}
              onChange={(e) => setRemember(e.target.checked)}
              className="size-4 rounded border-line-strong accent-[var(--accent)]"
            />
            Recordar usuario en este equipo
          </motion.label>

          <motion.div {...enter(0.55)} className="flex flex-col gap-3">
            <Button type="submit" size="lg" loading={phase === 'verifying'} disabled={busy || locked} className="w-full">
              {locked ? `Disponible en ${secondsLeft} s` : phase === 'verifying' ? 'Verificando' : 'Iniciar sesión'}
            </Button>
            <p
              id="login-status"
              role="status"
              aria-live="polite"
              className={`min-h-10 text-center text-sm ${statusTone}`}
            >
              {locked ? `${message} Vuelve a intentarlo en ${secondsLeft} s.` : message}
            </p>
          </motion.div>
        </form>

        <motion.p {...enter(0.6)} className="text-center text-sm">
          <Link to="/recuperar" className="text-muted underline-offset-4 hover:text-text hover:underline">
            ¿Olvidaste tu contraseña?
          </Link>
        </motion.p>
      </div>
    </main>
  )
}

/** Rejilla de puntos muy tenue con un leve desplazamiento de profundidad según el cursor. */
function DotField() {
  const ref = useRef<HTMLDivElement>(null)
  const reduced = useReducedMotion()
  useEffect(() => {
    if (reduced || window.matchMedia('(hover: none)').matches) return
    let frame = 0
    const onMove = (e: PointerEvent) => {
      if (frame) return
      frame = requestAnimationFrame(() => {
        frame = 0
        const x = (e.clientX / window.innerWidth - 0.5) * -6
        const y = (e.clientY / window.innerHeight - 0.5) * -6
        if (ref.current) ref.current.style.transform = `translate3d(${x}px, ${y}px, 0)`
      })
    }
    window.addEventListener('pointermove', onMove, { passive: true })
    return () => {
      window.removeEventListener('pointermove', onMove)
      cancelAnimationFrame(frame)
    }
  }, [reduced])
  return (
    <div
      ref={ref}
      aria-hidden
      className="pointer-events-none absolute -inset-4 transition-transform duration-500 ease-out"
      style={{
        backgroundImage: 'radial-gradient(circle, var(--text-muted) 0.8px, transparent 1.2px)',
        backgroundSize: '22px 22px',
        opacity: 0.16,
        maskImage: 'radial-gradient(ellipse 60% 55% at 50% 45%, black, transparent)',
      }}
    />
  )
}
