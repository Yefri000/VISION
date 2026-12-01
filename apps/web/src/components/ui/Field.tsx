import { forwardRef, useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from 'react'
import { cn } from './cn'

export const controlClass =
  'h-10 rounded-control border border-line-strong bg-surface px-3 text-sm text-text placeholder:text-muted/70 transition-[border-color,box-shadow] duration-150 focus:border-accent focus:outline-none focus:ring-3 focus:ring-accent/20 aria-invalid:border-danger aria-invalid:focus:ring-danger/20 disabled:opacity-60'

export const inputClass = `${controlClass} w-full`

type FieldProps = {
  label: string
  error?: string
  hint?: string
  trailing?: ReactNode
}

export const TextField = forwardRef<HTMLInputElement, FieldProps & InputHTMLAttributes<HTMLInputElement>>(
  function TextField({ label, error, hint, trailing, className, id, ...rest }, ref) {
    const auto = useId()
    const fid = id ?? auto
    const describedBy = error ? `${fid}-err` : hint ? `${fid}-hint` : undefined
    return (
      <div className={cn('flex flex-col gap-1.5', className)}>
        <label htmlFor={fid} className="text-sm font-medium text-text">
          {label}
        </label>
        <div className="relative">
          <input
            ref={ref}
            id={fid}
            aria-invalid={error ? true : undefined}
            aria-describedby={describedBy}
            className={cn(inputClass, trailing ? 'pr-11' : undefined)}
            {...rest}
          />
          {trailing && <div className="absolute inset-y-0 right-1 flex items-center">{trailing}</div>}
        </div>
        {error ? (
          <p id={`${fid}-err`} className="text-sm text-danger">
            {error}
          </p>
        ) : hint ? (
          <p id={`${fid}-hint`} className="text-xs text-muted">
            {hint}
          </p>
        ) : null}
      </div>
    )
  },
)

export function SelectField({
  label,
  error,
  className,
  id,
  children,
  ...rest
}: FieldProps & SelectHTMLAttributes<HTMLSelectElement>) {
  const auto = useId()
  const fid = id ?? auto
  return (
    <div className={cn('flex flex-col gap-1.5', className)}>
      <label htmlFor={fid} className="text-sm font-medium text-text">
        {label}
      </label>
      <select
        id={fid}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${fid}-err` : undefined}
        className={cn(inputClass, 'pr-8')}
        {...rest}
      >
        {children}
      </select>
      {error && (
        <p id={`${fid}-err`} className="text-sm text-danger">
          {error}
        </p>
      )}
    </div>
  )
}
