import {
  Bell,
  Camera,
  FileBarChart,
  Footprints,
  Home,
  LayoutDashboard,
  LogOut,
  Menu,
  MonitorPlay,
  ScanFace,
  ScrollText,
  Settings,
  UserRound,
  Users,
  UsersRound,
  X,
  type LucideIcon,
} from 'lucide-react'
import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { toast } from 'sonner'
import { VisionEye } from '@/brand/eye/VisionEye'
import { Wordmark } from '@/brand/Wordmark'
import { ThemeToggle } from '@/components/ThemeToggle'
import { cn } from '@/components/ui/cn'
import { api } from '@/lib/api'
import { useCan, useSession, useSetSession } from '@/features/auth/session'

type NavItem = { to: string; label: string; icon: LucideIcon; perm: string | null; ready: boolean }

/**
 * Navegación completa (docs/README, sección 21). Solo se muestran los módulos que el usuario puede usar
 * y que ya están implementados; el resto aparece cuando su fase se entrega.
 */
export const NAV: NavItem[] = [
  { to: '/', label: 'Inicio', icon: Home, perm: null, ready: true },
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, perm: 'dashboard.view', ready: false },
  { to: '/monitoreo', label: 'Monitoreo', icon: MonitorPlay, perm: 'monitoring.view', ready: false },
  { to: '/reconocimiento', label: 'Reconocimiento facial', icon: ScanFace, perm: 'recognition.view', ready: false },
  { to: '/personas', label: 'Personas', icon: UserRound, perm: 'persons.view', ready: false },
  { to: '/residentes', label: 'Residentes', icon: UsersRound, perm: 'residents.view', ready: false },
  { to: '/movimientos', label: 'Movimientos', icon: Footprints, perm: 'movements.view', ready: false },
  { to: '/alertas', label: 'Alertas', icon: Bell, perm: 'alerts.view', ready: false },
  { to: '/camaras', label: 'Cámaras', icon: Camera, perm: 'cameras.view', ready: false },
  { to: '/visitantes', label: 'Visitantes', icon: UsersRound, perm: 'visitors.view', ready: false },
  { to: '/reportes', label: 'Reportes', icon: FileBarChart, perm: 'reports.view', ready: false },
  { to: '/usuarios', label: 'Usuarios y roles', icon: Users, perm: 'users.view', ready: true },
  { to: '/auditoria', label: 'Auditoría', icon: ScrollText, perm: 'audit.view', ready: false },
  { to: '/configuracion', label: 'Configuración', icon: Settings, perm: 'settings.view', ready: false },
]

export function useLogout() {
  const setSession = useSetSession()
  const navigate = useNavigate()
  return async () => {
    try {
      await api('/auth/logout', { method: 'POST' })
    } finally {
      setSession(null)
      navigate('/login', { replace: true })
    }
  }
}

export function AppLayout() {
  const { data: me } = useSession()
  const can = useCan()
  const logout = useLogout()
  const location = useLocation()
  const [menuOpen, setMenuOpen] = useState(false)

  useEffect(() => setMenuOpen(false), [location.pathname])

  if (!me) return null
  const items = NAV.filter((i) => i.ready && (i.perm === null || can(i.perm)))

  const sidebar = (
    <nav aria-label="Principal" className="flex h-full flex-col">
      <div className="flex items-center gap-3 px-5 pb-6 pt-5">
        <VisionEye state="neutral" size={40} className="w-10" />
        <Wordmark className="text-[0.95rem] text-text" />
      </div>
      <ul className="flex flex-1 flex-col gap-0.5 px-3">
        {items.map(({ to, label, icon: Icon }) => (
          <li key={to}>
            <NavLink
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                cn(
                  'flex h-9 items-center gap-3 rounded-control px-3 text-sm transition-colors',
                  isActive ? 'bg-accent-soft font-medium text-accent' : 'text-muted hover:bg-surface-2 hover:text-text',
                )
              }
            >
              <Icon className="size-4 shrink-0" aria-hidden />
              {label}
            </NavLink>
          </li>
        ))}
      </ul>
      <div className="border-t border-line p-3">
        <div className="flex items-center gap-2 px-2 py-1.5">
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium">{me.user.full_name}</p>
            <p className="truncate text-xs text-muted">{me.user.role.name}</p>
          </div>
          <ThemeToggle />
          <button
            type="button"
            onClick={logout}
            aria-label="Cerrar sesión"
            title="Cerrar sesión"
            className="grid size-9 place-items-center rounded-control text-muted transition-colors hover:bg-surface-2 hover:text-text"
          >
            <LogOut className="size-4" />
          </button>
        </div>
      </div>
    </nav>
  )

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[240px_1fr]">
      <aside className="sticky top-0 hidden h-dvh border-r border-line bg-surface lg:block">{sidebar}</aside>

      <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-surface/90 px-4 backdrop-blur lg:hidden">
        <button
          type="button"
          aria-label="Abrir menú"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen(true)}
          className="grid size-9 place-items-center rounded-control text-muted hover:bg-surface-2"
        >
          <Menu className="size-5" />
        </button>
        <Wordmark className="text-sm" />
      </header>

      {menuOpen && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Menú">
          <button
            type="button"
            aria-label="Cerrar menú"
            className="absolute inset-0 bg-[#050913]/50"
            onClick={() => setMenuOpen(false)}
          />
          <div className="absolute inset-y-0 left-0 w-[min(280px,85vw)] border-r border-line bg-surface shadow-float">
            <button
              type="button"
              aria-label="Cerrar menú"
              onClick={() => setMenuOpen(false)}
              className="absolute right-3 top-4 grid size-9 place-items-center rounded-control text-muted hover:bg-surface-2"
            >
              <X className="size-5" />
            </button>
            {sidebar}
          </div>
        </div>
      )}

      <main className="min-w-0 px-4 py-6 sm:px-8 sm:py-8">
        <Outlet />
      </main>
    </div>
  )
}

/** Escucha la expiración de sesión desde cualquier petición y vuelve al login. */
export function SessionWatcher() {
  const setSession = useSetSession()
  const navigate = useNavigate()
  const location = useLocation()
  useEffect(() => {
    const onExpired = () => {
      setSession(null)
      toast('Tu sesión terminó. Inicia sesión de nuevo.')
      navigate(`/login?next=${encodeURIComponent(location.pathname)}`, { replace: true })
    }
    window.addEventListener('vision:session-expired', onExpired)
    return () => window.removeEventListener('vision:session-expired', onExpired)
  }, [setSession, navigate, location.pathname])
  return null
}
