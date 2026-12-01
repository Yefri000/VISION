import { lazy, Suspense, useEffect, type ComponentType, type ReactNode } from 'react'
import { createBrowserRouter, Navigate, Outlet, useLocation } from 'react-router'
import { ChangePasswordPage } from '@/features/auth/ChangePasswordPage'
import { LoginPage } from '@/features/auth/LoginPage'
import { RecoverPage } from '@/features/auth/RecoverPage'
import { useCan, useSession } from '@/features/auth/session'
import { AppLayout, NAV, SessionWatcher } from './AppLayout'

/** Cada módulo se descarga solo cuando se abre. */
function page<M>(load: () => Promise<M>, name: keyof M & string) {
  const C = lazy(async () => ({ default: (await load())[name] as ComponentType }))
  return (
    <Suspense fallback={<div className="h-40 animate-pulse rounded-panel bg-surface-2" />}>
      <C />
    </Suspense>
  )
}

function Splash() {
  return <div className="min-h-dvh" aria-busy="true" />
}

/** Exige sesión. Con contraseña temporal, solo permite la pantalla de cambio. */
function RequireSession({ allowPending = false }: { allowPending?: boolean }) {
  const { data: me, isPending, isError, refetch, isFetching } = useSession()
  const location = useLocation()
  if (isPending) return <Splash />
  if (isError && me === undefined) return <Offline retry={() => refetch()} busy={isFetching} />
  if (!me) return <Navigate to={`/login?next=${encodeURIComponent(location.pathname)}`} replace />
  if (me.must_change_password && !allowPending) return <Navigate to="/cambiar-contrasena" replace />
  return (
    <>
      <SessionWatcher />
      <Outlet />
    </>
  )
}

/** Un corte breve del servidor no cierra la sesión: se ofrece reintentar. */
function Offline({ retry, busy }: { retry: () => void; busy: boolean }) {
  useEffect(() => {
    const t = window.setInterval(retry, 5000)
    return () => window.clearInterval(t)
  }, [retry])
  return (
    <div className="grid min-h-dvh place-items-center px-6 text-center">
      <div>
        <h1 className="text-lg font-semibold">No hay conexión con el servidor VISION</h1>
        <p className="mt-2 text-sm text-muted">Se reintenta automáticamente cada 5 segundos. Tu sesión sigue abierta.</p>
        <button onClick={retry} disabled={busy} className="mt-5 text-sm font-medium text-accent hover:underline">
          {busy ? 'Reintentando…' : 'Reintentar ahora'}
        </button>
      </div>
    </div>
  )
}

function GuestOnly({ children }: { children: ReactNode }) {
  const { data: me, isPending } = useSession()
  if (isPending) return <Splash />
  if (me) return <Navigate to={me.must_change_password ? '/cambiar-contrasena' : '/'} replace />
  return children
}

/** La seguridad la aplica el servidor; esto solo evita mostrar pantallas que responderían 403. */
function RequirePermission({ perm, children }: { perm: string; children: ReactNode }) {
  const can = useCan()
  if (!can(perm)) {
    return (
      <div className="mx-auto max-w-md py-20 text-center">
        <h1 className="text-lg font-semibold">No tienes acceso a esta sección</h1>
        <p className="mt-2 text-sm text-muted">Si lo necesitas para tu trabajo, pídelo a un administrador.</p>
      </div>
    )
  }
  return children
}

/** Inicio: el dashboard si hay permiso; si no, el primer módulo permitido. */
function Index() {
  const can = useCan()
  if (can('dashboard.view')) return page(() => import('@/features/dashboard/DashboardPage'), 'DashboardPage')
  const first = NAV.find((n) => n.perm && can(n.perm))
  return <Navigate to={first?.to ?? '/cuenta'} replace />
}

const guarded = (perm: string, el: ReactNode) => <RequirePermission perm={perm}>{el}</RequirePermission>

export const router = createBrowserRouter([
  { path: '/login', element: <GuestOnly><LoginPage /></GuestOnly> },
  { path: '/recuperar', element: <GuestOnly><RecoverPage /></GuestOnly> },
  {
    element: <RequireSession allowPending />,
    children: [{ path: '/cambiar-contrasena', element: <ChangePasswordPage /> }],
  },
  {
    element: <RequireSession />,
    children: [
      {
        element: <AppLayout />,
        children: [
          { index: true, element: <Index /> },
          { path: '/cuenta', element: page(() => import('@/features/home/HomePage'), 'HomePage') },
          { path: '/monitoreo', element: guarded('monitoring.view', page(() => import('@/features/monitoring/MonitoringPage'), 'MonitoringPage')) },
          { path: '/reconocimiento', element: guarded('recognition.view', page(() => import('@/features/recognition/RecognitionPage'), 'RecognitionPage')) },
          { path: '/personas', element: guarded('persons.view', page(() => import('@/features/persons/PersonsPage'), 'PersonsPage')) },
          { path: '/personas/:id', element: guarded('persons.view', page(() => import('@/features/persons/PersonDetailPage'), 'PersonDetailPage')) },
          { path: '/residentes', element: guarded('residents.view', page(() => import('@/features/residents/ResidentsPage'), 'ResidentsPage')) },
          { path: '/movimientos', element: guarded('movements.view', page(() => import('@/features/movements/MovementsPage'), 'MovementsPage')) },
          { path: '/alertas', element: guarded('alerts.view', page(() => import('@/features/alerts/AlertsPage'), 'AlertsPage')) },
          { path: '/camaras', element: guarded('cameras.view', page(() => import('@/features/cameras/CamerasPage'), 'CamerasPage')) },
          { path: '/visitantes', element: guarded('visitors.view', page(() => import('@/features/visitors/VisitorsPage'), 'VisitorsPage')) },
          { path: '/reportes', element: guarded('reports.view', page(() => import('@/features/reports/ReportsPage'), 'ReportsPage')) },
          { path: '/usuarios', element: guarded('users.view', page(() => import('@/features/users/UsersPage'), 'UsersPage')) },
          { path: '/auditoria', element: guarded('audit.view', page(() => import('@/features/audit/AuditPage'), 'AuditPage')) },
          { path: '/configuracion', element: guarded('settings.view', page(() => import('@/features/settings/SettingsPage'), 'SettingsPage')) },
          {
            path: '*',
            element: (
              <div className="py-20 text-center">
                <h1 className="text-lg font-semibold">Esta página no existe</h1>
              </div>
            ),
          },
        ],
      },
    ],
  },
])
