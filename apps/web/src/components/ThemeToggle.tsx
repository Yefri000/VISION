import { Moon, Sun } from 'lucide-react'
import { useState } from 'react'

type Theme = 'light' | 'dark'

export function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(() => (document.documentElement.dataset.theme as Theme) ?? 'light')
  const next: Theme = theme === 'dark' ? 'light' : 'dark'
  return (
    <button
      type="button"
      aria-label={next === 'dark' ? 'Usar tema oscuro' : 'Usar tema claro'}
      onClick={() => {
        document.documentElement.dataset.theme = next
        try {
          localStorage.setItem('vision.theme', next)
        } catch {
          /* sin almacenamiento */
        }
        setTheme(next)
      }}
      className="grid size-9 place-items-center rounded-control text-muted transition-colors hover:bg-surface-2 hover:text-text"
    >
      {theme === 'dark' ? <Sun className="size-4" /> : <Moon className="size-4" />}
    </button>
  )
}
