import { useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, Search, X } from 'lucide-react'
import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { Button } from '@/components/ui/Button'
import { cn } from '@/components/ui/cn'
import { controlClass, inputClass } from '@/components/ui/Field'
import { api } from '@/lib/api'
import type { Page } from '@/lib/types'
import type { Person } from '@/lib/types2'

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-sm text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

export function Panel({ title, actions, children, className }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn('rounded-panel border border-line bg-surface', className)}>
      {(title || actions) && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3.5">
          {title && <h2 className="font-semibold">{title}</h2>}
          {actions}
        </div>
      )}
      {children}
    </section>
  )
}

export function Pager({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  if (!total) return null
  const pages = Math.max(1, Math.ceil(total / pageSize))
  return (
    <div className="mt-3 flex items-center justify-between text-sm text-muted">
      <p className="tabular">
        {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, total)} de {total}
      </p>
      <div className="flex items-center gap-1">
        <Button variant="ghost" size="icon" aria-label="Página anterior" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          <ChevronLeft className="size-4" />
        </Button>
        <span className="tabular px-2">
          {page} / {pages}
        </span>
        <Button variant="ghost" size="icon" aria-label="Página siguiente" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          <ChevronRight className="size-4" />
        </Button>
      </div>
    </div>
  )
}

export function SearchInput({ value, onChange, placeholder, className }: { value: string; onChange: (v: string) => void; placeholder: string; className?: string }) {
  return (
    <label className={cn('relative min-w-56 flex-1', className)}>
      <span className="sr-only">{placeholder}</span>
      <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
      <input type="search" placeholder={placeholder} value={value} onChange={(e) => onChange(e.target.value)} className={cn(inputClass, 'pl-9')} />
    </label>
  )
}

export function FilterSelect({ label, value, onChange, children, className }: { label: string; value: string; onChange: (v: string) => void; children: ReactNode; className?: string }) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={cn(controlClass, 'min-w-36 flex-1 sm:flex-none', className)}>
      {children}
    </select>
  )
}

/** Tabla con estados de carga, error y vacío consistentes. */
export function DataTable({
  head,
  minWidth = 760,
  loading,
  error,
  onRetry,
  empty,
  fetching,
  children,
}: {
  head: ReactNode
  minWidth?: number
  loading?: boolean
  error?: Error | null
  onRetry?: () => void
  empty?: { title: string; hint?: string } | null
  fetching?: boolean
  children?: ReactNode
}) {
  return (
    <div className="relative overflow-x-auto rounded-panel border border-line bg-surface">
      <table className="w-full text-sm" style={{ minWidth }}>
        <thead>
          <tr className="border-b border-line text-left text-muted [&>th]:px-4 [&>th]:py-3 [&>th]:font-medium">{head}</tr>
        </thead>
        <tbody className={cn('divide-y divide-line transition-opacity', fetching && 'opacity-70')}>
          {loading &&
            Array.from({ length: 4 }, (_, i) => (
              <tr key={i}>
                <td colSpan={20} className="px-4 py-4">
                  <div className="h-4 w-2/3 animate-pulse rounded bg-surface-2" />
                </td>
              </tr>
            ))}
          {error && (
            <tr>
              <td colSpan={20} className="px-4 py-10 text-center text-danger">
                {error.message}{' '}
                {onRetry && (
                  <button className="underline" onClick={onRetry}>
                    Reintentar
                  </button>
                )}
              </td>
            </tr>
          )}
          {empty && (
            <tr>
              <td colSpan={20} className="px-4 py-14 text-center">
                <p className="font-medium">{empty.title}</p>
                {empty.hint && <p className="mt-1 text-muted">{empty.hint}</p>}
              </td>
            </tr>
          )}
          {children}
        </tbody>
      </table>
    </div>
  )
}

export function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: 'danger' | 'ok' }) {
  return (
    <div className="min-w-0">
      <p className="text-sm text-muted">{label}</p>
      <p className={cn('tabular mt-1 text-2xl font-semibold', tone === 'danger' && 'text-danger', tone === 'ok' && 'text-ok')}>{value}</p>
      {hint && <p className="mt-0.5 text-xs text-muted">{hint}</p>}
    </div>
  )
}

/** Imagen protegida servida por la API (la cookie de sesión viaja con la petición). */
export function SecureImage({ src, alt, className }: { src: string; alt: string; className?: string }) {
  const [failed, setFailed] = useState(false)
  useEffect(() => setFailed(false), [src])
  if (failed) return <div className={cn('grid place-items-center bg-surface-2 text-xs text-muted', className)}>Sin imagen</div>
  return <img src={src} alt={alt} loading="lazy" className={cn('bg-surface-2 object-cover', className)} onError={() => setFailed(true)} />
}

/** Buscador de personas con lista desplegable accesible. */
export function PersonPicker({
  label,
  value,
  onChange,
  category,
  excludeCategory,
  error,
}: {
  label: string
  value: { id: string; name: string } | null
  onChange: (p: { id: string; name: string } | null) => void
  category?: string
  excludeCategory?: string
  error?: string
}) {
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const id = useId()
  const box = useRef<HTMLDivElement>(null)
  const results = useQuery({
    queryKey: ['person-picker', q, category],
    queryFn: () => api<Page<Person>>('/persons', { params: { q, category, page_size: 8 } }),
    enabled: open && q.trim().length >= 2,
  })
  const items = (results.data?.items ?? []).filter((p) => !excludeCategory || p.category.code !== excludeCategory)
  useEffect(() => {
    const close = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false)
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [])

  if (value) {
    return (
      <div className="flex flex-col gap-1.5">
        <span className="text-sm font-medium">{label}</span>
        <div className="flex h-10 items-center justify-between rounded-control border border-line-strong bg-surface-2 pl-3 pr-1 text-sm">
          <span className="truncate font-medium">{value.name}</span>
          <Button variant="ghost" size="icon" aria-label={`Quitar ${value.name}`} onClick={() => onChange(null)}>
            <X className="size-4" />
          </Button>
        </div>
      </div>
    )
  }
  return (
    <div ref={box} className="relative flex flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <input
        id={id}
        role="combobox"
        aria-expanded={open}
        aria-controls={`${id}-list`}
        aria-invalid={error ? true : undefined}
        autoComplete="off"
        placeholder="Escribe al menos 2 letras del nombre o el código"
        className={inputClass}
        value={q}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setQ(e.target.value)
          setOpen(true)
          setActive(0)
        }}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') setActive((a) => Math.min(a + 1, items.length - 1))
          else if (e.key === 'ArrowUp') setActive((a) => Math.max(a - 1, 0))
          else if (e.key === 'Enter' && items[active]) {
            e.preventDefault()
            onChange({ id: items[active].id, name: items[active].full_name })
            setOpen(false)
          } else if (e.key === 'Escape') setOpen(false)
        }}
      />
      {error && <p className="text-sm text-danger">{error}</p>}
      {open && q.trim().length >= 2 && (
        <ul id={`${id}-list`} role="listbox" className="absolute top-full z-50 mt-1 max-h-64 w-full overflow-y-auto rounded-panel border border-line bg-surface p-1 shadow-float">
          {results.isFetching && items.length === 0 && <li className="px-3 py-2 text-sm text-muted">Buscando…</li>}
          {!results.isFetching && items.length === 0 && <li className="px-3 py-2 text-sm text-muted">Sin resultados</li>}
          {items.map((p, i) => (
            <li
              key={p.id}
              role="option"
              aria-selected={i === active}
              onMouseDown={(e) => {
                e.preventDefault()
                onChange({ id: p.id, name: p.full_name })
                setOpen(false)
              }}
              onMouseEnter={() => setActive(i)}
              className={cn('cursor-default rounded-control px-3 py-2 text-sm', i === active && 'bg-surface-2')}
            >
              <span className="font-medium">{p.full_name}</span>
              <span className="ml-2 text-xs text-muted">
                {p.category.name}
                {p.institutional_code ? `, ${p.institutional_code}` : ''}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export function Segmented<T extends string>({ value, onChange, options, label }: { value: T; onChange: (v: T) => void; options: [T, string][]; label: string }) {
  return (
    <div role="tablist" aria-label={label} className="flex gap-1 border-b border-line">
      {options.map(([key, text]) => (
        <button
          key={key}
          role="tab"
          aria-selected={value === key}
          onClick={() => onChange(key)}
          className={cn(
            '-mb-px border-b-2 px-3 pb-2.5 pt-1 text-sm transition-colors',
            value === key ? 'border-accent font-medium text-text' : 'border-transparent text-muted hover:text-text',
          )}
        >
          {text}
        </button>
      ))}
    </div>
  )
}
