import { animate, motion, useMotionValue, useReducedMotion, useSpring, useTransform } from 'motion/react'
import { useEffect, useId, useRef } from 'react'

/**
 * Símbolo de VISION: un ojo de instrumento óptico (docs/04-login-identidad.md §4.2–4.3).
 * Solo se animan transformaciones, opacidad y el trazado de los párpados.
 */

export type EyeState =
  | 'neutral' // sigue el cursor
  | 'attentive' // mira hacia un campo enfocado
  | 'guarded' // escribiendo la contraseña: párpados a media altura
  | 'open' // contraseña visible: párpados más abiertos
  | 'verifying' // escaneo mientras responde el servidor
  | 'success' // confirmado por el servidor
  | 'error' // credenciales rechazadas
  | 'locked' // bloqueo temporal: el anillo se vacía como cuenta regresiva

type Point = { x: number; y: number }

type Props = {
  state: EyeState
  /** Punto en coordenadas de pantalla hacia el que mirar (p. ej., el campo enfocado). */
  lookAt?: Point | null
  /** Fracción restante del bloqueo, de 1 a 0. Solo en `locked`. */
  lockRemaining?: number
  size?: number
  className?: string
}

const TICKS = 48
const CX = 100
const CY = 60
const MAX_X = 22
const MAX_Y = 11

const APERTURE: Record<EyeState, number> = {
  neutral: 1,
  attentive: 1.06,
  guarded: 0.52,
  open: 1.16,
  verifying: 1,
  success: 1,
  error: 0.9,
  locked: 0.74,
}

const DILATION: Record<EyeState, number> = {
  neutral: 1,
  attentive: 1.1,
  guarded: 0.95,
  open: 0.82,
  verifying: 1.05,
  success: 1.15,
  error: 0.85,
  locked: 0.8,
}

const COLOR: Record<EyeState, string> = {
  neutral: 'var(--accent)',
  attentive: 'var(--accent)',
  guarded: 'var(--accent)',
  open: 'var(--accent)',
  verifying: 'var(--accent)',
  success: 'var(--ok)',
  error: 'var(--danger)',
  locked: 'var(--danger)',
}

/** Contorno almendrado; `a` es la apertura (0 = cerrado, 1 = reposo). */
function lidPath(a: number) {
  const top = CY - 80 * a
  const bottom = CY + 80 * Math.min(a, 1) * 0.92
  return `M10 ${CY} Q${CX} ${top} 190 ${CY} Q${CX} ${bottom} 10 ${CY} Z`
}

function towards(target: Point, rect: DOMRect): Point {
  const cx = rect.left + rect.width / 2
  const cy = rect.top + rect.height / 2
  const dx = target.x - cx
  const dy = target.y - cy
  const dist = Math.hypot(dx, dy) || 1
  const reach = Math.tanh(dist / 320)
  return { x: (dx / dist) * MAX_X * reach, y: (dy / dist) * MAX_Y * reach }
}

export function VisionEye({ state, lookAt, lockRemaining = 1, size = 160, className }: Props) {
  const uid = useId().replace(/:/g, '')
  const svgRef = useRef<SVGSVGElement>(null)
  const reduced = useReducedMotion()

  const spring = { stiffness: 170, damping: 22, mass: 0.9 }
  const px = useSpring(0, spring)
  const py = useSpring(0, spring)
  const aperture = useSpring(0, { stiffness: 260, damping: 26 })
  const dilation = useSpring(1, { stiffness: 200, damping: 20 })
  const blink = useMotionValue(1)
  const shake = useMotionValue(0)

  const d = useTransform(() => lidPath(aperture.get() * blink.get()))
  const glintX = useTransform(px, (v) => v * 0.55)
  const glintY = useTransform(py, (v) => v * 0.55)

  // Apertura y dilatación según el estado.
  useEffect(() => {
    if (reduced) {
      aperture.jump(APERTURE[state])
      dilation.jump(DILATION[state])
    } else {
      aperture.set(APERTURE[state])
      dilation.set(DILATION[state])
    }
  }, [state, reduced, aperture, dilation])

  // Dirección de la mirada.
  const stateRef = useRef(state)
  stateRef.current = state
  const lookRef = useRef(lookAt)
  lookRef.current = lookAt

  useEffect(() => {
    const svg = svgRef.current
    if (!svg) return
    if (reduced) {
      px.jump(0)
      py.jump(0)
      return
    }
    const s = state
    if (s === 'guarded') {
      px.set(-4)
      py.set(6)
      return
    }
    if (s === 'verifying' || s === 'success' || s === 'locked' || s === 'error') {
      px.set(0)
      py.set(0)
      return
    }
    if (s === 'attentive' && lookAt) {
      const p = towards(lookAt, svg.getBoundingClientRect())
      px.set(p.x)
      py.set(p.y)
      return
    }

    const coarse = window.matchMedia('(hover: none)').matches
    if (coarse) {
      // Sin cursor: barridos lentos de exploración.
      let timer = 0
      const wander = () => {
        const angle = Math.random() * Math.PI * 2
        const r = 0.35 + Math.random() * 0.55
        px.set(Math.cos(angle) * MAX_X * r)
        py.set(Math.sin(angle) * MAX_Y * r)
        timer = window.setTimeout(wander, 2000 + Math.random() * 2000)
      }
      wander()
      return () => window.clearTimeout(timer)
    }

    let frame = 0
    let last: Point | null = null
    const onMove = (e: PointerEvent) => {
      last = { x: e.clientX, y: e.clientY }
      if (frame) return
      frame = requestAnimationFrame(() => {
        frame = 0
        if (!last || !svgRef.current) return
        const p = towards(last, svgRef.current.getBoundingClientRect())
        px.set(p.x)
        py.set(p.y)
      })
    }
    window.addEventListener('pointermove', onMove, { passive: true })
    return () => {
      window.removeEventListener('pointermove', onMove)
      cancelAnimationFrame(frame)
    }
  }, [state, lookAt, reduced, px, py])

  // Parpadeo ocasional en reposo.
  useEffect(() => {
    if (reduced) return
    let timer = 0
    const schedule = () => {
      timer = window.setTimeout(() => {
        const s = stateRef.current
        if (s === 'neutral' || s === 'attentive' || s === 'open') {
          animate(blink, [1, 0.05, 1], { duration: 0.24, times: [0, 0.45, 1], ease: 'easeInOut' })
        }
        schedule()
      }, 4000 + Math.random() * 3000)
    }
    schedule()
    return () => window.clearTimeout(timer)
  }, [reduced, blink])

  // Apertura inicial: el ojo se abre al montar.
  useEffect(() => {
    if (reduced) aperture.jump(APERTURE[stateRef.current])
  }, [reduced, aperture])

  // Rechazo: movimiento lateral corto.
  useEffect(() => {
    if (state !== 'error' || reduced) return
    const controls = animate(shake, [0, -9, 8, -5, 3, 0], { duration: 0.36, ease: 'easeOut' })
    return () => controls.stop()
  }, [state, reduced, shake])

  const litTicks = state === 'locked' ? Math.ceil(TICKS * Math.max(0, Math.min(1, lockRemaining))) : TICKS
  const color = COLOR[state]
  const scanning = state === 'verifying' && !reduced

  return (
    <motion.svg
      ref={svgRef}
      viewBox="0 0 200 120"
      width={size}
      height={(size * 120) / 200}
      aria-hidden="true"
      className={className}
      style={{ color, x: shake, transition: 'color 260ms ease', overflow: 'visible' }}
    >
      <defs>
        <clipPath id={`clip-${uid}`}>
          <motion.path d={d} />
        </clipPath>
        <radialGradient id={`iris-${uid}`}>
          <stop offset="0%" stopColor="currentColor" stopOpacity="0.15" />
          <stop offset="58%" stopColor="currentColor" stopOpacity="0.45" />
          <stop offset="100%" stopColor="currentColor" stopOpacity="0.95" />
        </radialGradient>
        <filter id={`glow-${uid}`} x="-50%" y="-50%" width="200%" height="200%">
          <feGaussianBlur stdDeviation="9" />
        </filter>
      </defs>

      {/* Brillo exterior del color del estado. */}
      <motion.circle
        cx={CX}
        cy={CY}
        r={34}
        fill="currentColor"
        filter={`url(#glow-${uid})`}
        animate={{ opacity: state === 'neutral' || state === 'guarded' ? 0.22 : 0.5 }}
        transition={{ duration: 0.3 }}
      />

      <motion.path d={d} fill="var(--eye-sclera)" />

      <g clipPath={`url(#clip-${uid})`}>
        <motion.g style={{ x: px, y: py }}>
          {/* Anillo de retícula: gira al verificar y se vacía en el bloqueo. */}
          <g
            style={{
              transformOrigin: `${CX}px ${CY}px`,
              transformBox: 'view-box',
              animation: scanning ? 'vision-spin 2.4s linear infinite' : undefined,
            }}
          >
            {Array.from({ length: TICKS }, (_, i) => {
              const angle = (i / TICKS) * Math.PI * 2 - Math.PI / 2
              const long = i % 4 === 0
              const r1 = 33.5
              const r2 = long ? 38.5 : 36.5
              return (
                <line
                  key={i}
                  x1={CX + Math.cos(angle) * r1}
                  y1={CY + Math.sin(angle) * r1}
                  x2={CX + Math.cos(angle) * r2}
                  y2={CY + Math.sin(angle) * r2}
                  stroke="currentColor"
                  strokeWidth={long ? 1.4 : 0.9}
                  strokeLinecap="round"
                  style={{ opacity: i < litTicks ? 0.9 : 0.12, transition: 'opacity 400ms ease' }}
                />
              )
            })}
          </g>
          <circle cx={CX} cy={CY} r={30} fill={`url(#iris-${uid})`} />
          <circle cx={CX} cy={CY} r={30} fill="none" stroke="currentColor" strokeWidth="1" opacity="0.9" />
          <circle cx={CX} cy={CY} r={21} fill="none" stroke="currentColor" strokeWidth="0.6" opacity="0.35" />
          <motion.circle
            cx={CX}
            cy={CY}
            r={11}
            fill="#03060e"
            style={{ scale: dilation, transformOrigin: `${CX}px ${CY}px`, transformBox: 'view-box' }}
          />
        </motion.g>
        <motion.circle cx={CX - 7} cy={CY - 8} r={3.2} fill="white" opacity={0.85} style={{ x: glintX, y: glintY }} />
        {scanning && (
          <rect
            x={CX - 60}
            y={0}
            width={120}
            height={1.6}
            fill="currentColor"
            opacity={0.85}
            style={{ animation: 'vision-scan 1.3s ease-in-out infinite alternate' }}
          />
        )}
      </g>

      <motion.path d={d} fill="none" stroke="currentColor" strokeOpacity={0.55} strokeWidth={1.4} />
    </motion.svg>
  )
}
