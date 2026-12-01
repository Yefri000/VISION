import type { ReactNode } from 'react'
import { createBrowserRouter, Navigate, Outlet, useLocation } from 'react-router'
import { ChangePasswordPage } from '@/features/auth/ChangePasswordPage'
import { LoginPage } from '@/features/auth/LoginPage'
import { RecoverPage } from '@/features/auth/RecoverPage'
import { useCan, useSession } from '@/features/auth/session'
import { HomePage } from '@/features/home/HomePage'
import { UsersPage } from '@/features/users/UsersPage'
import { AppLayout, SessionWatcher } from './AppLayout'

function Splash() {
  return <div className="min-h-dvh" aria-busy="true" />
}

/** Exige sesión. Con contraseña temporal, solo permite la pantalla de cambio. */
function RequireSession({ allowPending = false }: { allowPending?: boolean }) {
  const { data: me, isPending } = useSession()
  const location = useLocation()
  if (isPending) return <Splash />
  if (!me) return <Navigate to={`/login?next=${encodeURIComponent(location.pathname)}`} replace />
  if (me.must_change_password && !allowPending) return <Navigate to="/cambiar-contrasena" replace />
  return (
    <>
      <SessionWatcher />
      <Outlet />
    </>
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
          { index: true, element: <HomePage /> },
          { path: '/usuarios', element: <RequirePermission perm="users.view"><UsersPage /></RequirePermission> },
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
