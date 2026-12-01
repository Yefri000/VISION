import { ArrowLeft } from 'lucide-react'
import { Link } from 'react-router'
import { VisionEye } from '@/brand/eye/VisionEye'

/**
 * Recuperación de contraseña. Mientras no exista correo institucional (decisión D-04), el único
 * procedimiento seguro es el restablecimiento por un administrador, que entrega una contraseña
 * temporal de un solo uso y cierra todas las sesiones anteriores.
 */
export function RecoverPage() {
  return (
    <main className="grid min-h-dvh place-items-center px-5 py-8">
      <div className="w-full max-w-[400px]">
        <VisionEye state="neutral" size={112} className="mx-auto" />
        <h1 className="mt-6 text-center text-xl font-semibold">Recuperar el acceso</h1>
        <div className="mt-6 space-y-4 text-sm leading-relaxed text-muted">
          <p>
            Por seguridad, VISION no muestra ni envía contraseñas. Para recuperar el acceso, pide a un administrador
            del sistema que restablezca tu contraseña.
          </p>
          <ol className="list-decimal space-y-2 pl-5">
            <li>El administrador genera una contraseña temporal de un solo uso.</li>
            <li>Todas tus sesiones abiertas se cierran en ese momento.</li>
            <li>Al entrar con la contraseña temporal, VISION te pedirá crear una nueva.</li>
          </ol>
          <p>Identifícate en persona con el administrador; nunca compartas tu contraseña por mensaje o correo.</p>
        </div>
        <Link
          to="/login"
          className="mt-8 inline-flex items-center gap-2 text-sm font-medium text-accent hover:underline underline-offset-4"
        >
          <ArrowLeft className="size-4" />
          Volver al inicio de sesión
        </Link>
      </div>
    </main>
  )
}
