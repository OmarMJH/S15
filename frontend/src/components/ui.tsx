import type { ReactNode } from 'react'

import { ApiError } from '../api/client'
import { cx } from '../lib/cx'

export function Card({
  title,
  actions,
  children,
  className,
}: {
  title?: ReactNode
  actions?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={cx('rounded-lg border border-line bg-surface p-4', className)}>
      {(title ?? actions) && (
        <header className="mb-3 flex flex-wrap items-center justify-between gap-2">
          {title && <h2 className="text-sm font-semibold text-ink">{title}</h2>}
          {actions}
        </header>
      )}
      {children}
    </section>
  )
}

export interface SegmentOption<T extends string> {
  value: T
  label: string
  disabled?: boolean
}

/** Grupo de opciones exclusivas (rango, intervalo, periodo…). */
export function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: T
  options: SegmentOption<T>[]
  onChange: (value: T) => void
}) {
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className="inline-flex rounded-md border border-line bg-surface-2 p-0.5"
    >
      {options.map((opt) => (
        <button
          key={opt.value}
          type="button"
          role="radio"
          aria-checked={opt.value === value}
          disabled={opt.disabled}
          onClick={() => {
            onChange(opt.value)
          }}
          className={cx(
            'rounded px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-40',
            opt.value === value ? 'bg-surface text-ink shadow-sm' : 'text-ink-2 hover:text-ink',
          )}
        >
          {opt.label}
        </button>
      ))}
    </div>
  )
}

/** Interruptor para activar/desactivar un indicador o panel. */
export function Toggle({
  label,
  checked,
  onChange,
  swatch,
}: {
  label: string
  checked: boolean
  onChange: (checked: boolean) => void
  swatch?: string
}) {
  return (
    <button
      type="button"
      aria-pressed={checked}
      onClick={() => {
        onChange(!checked)
      }}
      className={cx(
        'inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs transition-colors',
        checked ? 'border-accent bg-accent/10 text-ink' : 'border-line text-ink-2 hover:text-ink',
      )}
    >
      {swatch && (
        <span aria-hidden className="h-2 w-2 rounded-full" style={{ background: swatch }} />
      )}
      {label}
    </button>
  )
}

export function Button({
  children,
  onClick,
  disabled,
  label,
  type = 'button',
  variant = 'default',
}: {
  children: ReactNode
  onClick?: () => void
  disabled?: boolean
  /** Nombre accesible si el texto visible no basta ("Borrar" en una lista). */
  label?: string
  type?: 'button' | 'submit'
  variant?: 'default' | 'primary'
}) {
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      aria-label={label}
      className={cx(
        'rounded-md border px-3 py-1.5 text-xs font-medium disabled:opacity-40',
        variant === 'primary'
          ? 'border-accent bg-accent text-accent-ink hover:opacity-90'
          : 'border-line bg-surface text-ink hover:bg-surface-2',
      )}
    >
      {children}
    </button>
  )
}

export function Loading({ label = 'Cargando…' }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 py-8 text-sm text-ink-2">
      <span
        aria-hidden
        className="h-4 w-4 animate-spin rounded-full border-2 border-line border-t-accent"
      />
      {label}
    </div>
  )
}

export function ErrorState({ error }: { error: unknown }) {
  const message =
    error instanceof ApiError || error instanceof Error
      ? error.message
      : 'Error inesperado al consultar la API'
  return (
    <div role="alert" className="rounded-lg border border-down/40 bg-down/5 p-4 text-sm text-ink">
      <strong className="font-semibold">No se pudieron cargar los datos.</strong> {message}
    </div>
  )
}

/** Avisos de la API (datos atrasados, proveedor caído, falta configuración). */
export function Notices({ items }: { items: (string | null | undefined)[] }) {
  const list = items.filter((i): i is string => Boolean(i))
  if (list.length === 0) return null
  return (
    <ul
      className="space-y-1 rounded-lg border border-warn/30 bg-warn-bg p-3 text-xs text-ink"
      aria-label="Avisos"
    >
      {list.map((item) => (
        <li key={item} className="flex gap-2">
          <span aria-hidden className="text-warn">
            ⚠
          </span>
          <span>{item}</span>
        </li>
      ))}
    </ul>
  )
}

export function Unavailable({ note }: { note: string | null | undefined }) {
  return (
    <div className="rounded-lg border border-line bg-surface p-6 text-sm text-ink-2">
      <p className="font-medium text-ink">Fundamentales no disponibles</p>
      <p className="mt-1">{note ?? 'Sin datos para este ticker.'}</p>
    </div>
  )
}
