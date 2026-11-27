import type { ReactNode } from 'react'
import { Link } from 'react-router'

import type { JobRun, Tag } from '../../api/client'
import { useAddToWatchlist, useRemoveFromWatchlist, useWatchlist } from '../../api/hooks'
import { cx } from '../../lib/cx'

/** Etiqueta: punto de color de la paleta y el nombre (el color nunca va solo). */
export function TagChip({
  tag,
  children,
}: {
  tag: Pick<Tag, 'name' | 'color'>
  children?: ReactNode
}) {
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-line px-2 py-0.5 text-xs text-ink-2">
      <span
        aria-hidden
        className="h-2 w-2 shrink-0 rounded-full"
        style={{ background: `var(--series-${String(tag.color)})` }}
      />
      {tag.name}
      {children}
    </span>
  )
}

/** Botón de la ficha: agrega el ticker a la lista o lo quita. */
export function WatchButton({ ticker }: { ticker: string }) {
  const list = useWatchlist()
  const add = useAddToWatchlist()
  const remove = useRemoveFromWatchlist()
  const item = list.data?.items.find((i) => i.ticker === ticker)
  const busy = add.isPending || remove.isPending || list.isPending
  const error = add.error ?? remove.error

  const toggle = () => {
    if (!item) {
      add.mutate({ ticker, tags: [] })
      return
    }
    const loses = (item.notes ?? '') !== '' || item.tags.length > 0
    if (
      loses &&
      !window.confirm(`¿Quitar ${ticker} de la lista? Se pierden sus notas y etiquetas.`)
    )
      return
    remove.mutate(ticker)
  }

  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <button
        type="button"
        aria-pressed={Boolean(item)}
        disabled={busy}
        onClick={toggle}
        title={item ? 'Quitar de la lista de interés' : 'Agregar a la lista de interés'}
        className={cx(
          'inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium disabled:opacity-50',
          item
            ? 'border-accent bg-accent/10 text-ink'
            : 'border-line bg-surface text-ink hover:bg-surface-2',
        )}
      >
        <span aria-hidden>{item ? '★' : '☆'}</span>
        {add.isPending ? 'Agregando…' : item ? 'En tu lista' : 'Agregar a la lista'}
      </button>
      {item && (
        <Link to="/lista" className="text-xs text-accent underline">
          Ver lista
        </Link>
      )}
      {error && (
        <span role="alert" className="text-xs text-down">
          {error.message}
        </span>
      )}
    </span>
  )
}

const RUN_STATUS: Record<JobRun['status'], { icon: string; label: string; cls: string }> = {
  success: { icon: '✓', label: 'éxito', cls: 'text-up' },
  partial: { icon: '⚠', label: 'parcial', cls: 'text-warn' },
  error: { icon: '✗', label: 'error', cls: 'text-down' },
  interrupted: { icon: '✗', label: 'interrumpido', cls: 'text-down' },
  running: { icon: '…', label: 'en curso', cls: 'text-ink-2' },
}

export function RunStatus({ status }: { status: JobRun['status'] }) {
  const s = RUN_STATUS[status]
  return (
    <span className={s.cls}>
      <span aria-hidden>{s.icon}</span> {s.label}
    </span>
  )
}
