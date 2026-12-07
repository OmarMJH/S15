import { useState } from 'react'

import type { Tag, WatchlistItem } from '../../api/client'
import {
  useCreateTag,
  useDeleteTag,
  useJobs,
  useQuoteSettings,
  useRequestRefresh,
  useUpdateQuoteSettings,
  useUpdateWatchlistItem,
} from '../../api/hooks'
import { cx } from '../../lib/cx'
import { formatDateTime, formatMarketMoment } from '../../lib/format'
import { Card } from '../ui'
import { intervalLabel, runSummary } from '../../lib/jobs'
import { RunStatus, TagChip } from './parts'

// Si la solicitud sigue en cola después de esto, probablemente el worker no está corriendo.
const STUCK_MS = 2 * 60_000

/** Botón "Actualizar ahora" y estado de los jobs del worker. */
export function RefreshPanel() {
  const jobs = useJobs()
  const refresh = useRequestRefresh()
  const request = jobs.data?.request
  const active = request?.state === 'queued' || request?.state === 'running'
  // `dataUpdatedAt` avanza con cada consulta (cada 3 s mientras está en cola).
  const stuck =
    request?.state === 'queued' &&
    jobs.dataUpdatedAt - new Date(request.requested_at).getTime() > STUCK_MS

  return (
    <div className="space-y-1 text-right text-xs text-ink-2">
      <button
        type="button"
        disabled={active || refresh.isPending}
        onClick={() => {
          refresh.mutate()
        }}
        className="rounded-md border border-accent bg-accent px-3 py-1.5 text-xs font-medium text-accent-ink hover:opacity-90 disabled:opacity-50"
      >
        {active ? 'Actualizando…' : 'Actualizar ahora'}
      </button>
      <p aria-live="polite">
        {request?.state === 'queued' &&
          (stuck
            ? 'El worker no ha tomado la solicitud. ¿Está corriendo? Revisa `make ps`.'
            : 'En cola: el worker la toma en menos de un minuto.')}
        {request?.state === 'running' && 'El worker está actualizando la lista…'}
        {request?.state === 'done' && (
          <>
            Última actualización manual: {formatDateTime(request.done_at)}
            {request.runs.some((r) => r.status !== 'success') && ' (con avisos, ver abajo)'}
          </>
        )}
        {refresh.error && <span className="text-down">{refresh.error.message}</span>}
      </p>
    </div>
  )
}

/** Selector de cada cuánto se cotiza la lista con el mercado abierto. */
export function QuoteIntervalControl() {
  const settings = useQuoteSettings()
  const update = useUpdateQuoteSettings()
  const data = settings.data
  if (!data) return null
  const value = update.isPending ? update.variables : data.interval_minutes

  return (
    <div className="space-y-1 text-xs text-ink-2">
      <label htmlFor="quote-interval" className="block">
        Precios con el mercado abierto
      </label>
      <select
        id="quote-interval"
        value={String(value)}
        disabled={update.isPending}
        onChange={(e) => {
          update.mutate(Number(e.target.value))
        }}
        className="rounded-md border border-line bg-surface px-2 py-1 text-sm text-ink disabled:opacity-50"
      >
        {data.options.map((minutes) => (
          <option key={minutes} value={String(minutes)}>
            {intervalLabel(minutes)}
          </option>
        ))}
      </select>
      <p aria-live="polite">
        {update.error ? (
          <span className="text-down">{update.error.message}</span>
        ) : data.interval_minutes === 0 ? (
          'La lista usa el cierre diario.'
        ) : (
          <>
            {data.market_open ? 'Mercado abierto' : 'Mercado cerrado'}
            {data.next_slot && ` · próxima: ${formatMarketMoment(data.next_slot)} (Nueva York)`}
          </>
        )}
      </p>
    </div>
  )
}

/** Última ejecución de cada job, con su horario. */
export function JobsSummary() {
  const { data } = useJobs()
  if (!data) return null
  return (
    <ul
      className="grid gap-x-6 gap-y-1 text-xs text-ink-2 sm:grid-cols-3"
      aria-label="Jobs del worker"
    >
      {data.jobs.map((job) => (
        <li key={job.job}>
          <span className="font-medium text-ink">{job.label}</span>{' '}
          <span className="text-ink-muted">({job.schedule})</span>
          <br />
          {job.last_run ? (
            <>
              {formatDateTime(job.last_run.started_at)} · <RunStatus status={job.last_run.status} />
              {runSummary(job.last_run.stats) && ` · ${runSummary(job.last_run.stats)}`}
              {job.last_run.error && (
                <span className="block truncate text-down" title={job.last_run.error}>
                  {job.last_run.error}
                </span>
              )}
            </>
          ) : (
            <span className="text-ink-muted">Sin ejecuciones todavía</span>
          )}
        </li>
      ))}
    </ul>
  )
}

/** Notas y etiquetas de un ticker de la lista. */
export function EditPanel({
  item,
  tags,
  onClose,
}: {
  item: WatchlistItem
  tags: Tag[]
  onClose: () => void
}) {
  const [notes, setNotes] = useState(item.notes ?? '')
  const [selected, setSelected] = useState<number[]>(item.tags)
  const [newTag, setNewTag] = useState('')
  const update = useUpdateWatchlistItem()
  const create = useCreateTag()

  const toggle = (id: number) => {
    setSelected((s) => (s.includes(id) ? s.filter((t) => t !== id) : [...s, id]))
  }
  const addTag = () => {
    const name = newTag.trim()
    if (!name) return
    create.mutate(
      { name },
      {
        onSuccess: (tag) => {
          setSelected((s) => [...s, tag.id])
          setNewTag('')
        },
      },
    )
  }

  return (
    <Card title={`Editar ${item.ticker}`}>
      <form
        className="grid gap-4 md:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault()
          update.mutate({ ticker: item.ticker, notes, tags: selected }, { onSuccess: onClose })
        }}
      >
        <div>
          <label htmlFor="watch-notes" className="text-xs text-ink-2">
            Notas
          </label>
          <textarea
            id="watch-notes"
            value={notes}
            rows={4}
            maxLength={2000}
            onChange={(e) => {
              setNotes(e.target.value)
            }}
            placeholder="Por qué la sigues, precio de entrada, qué vigilar…"
            className="mt-1 w-full rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink placeholder:text-ink-muted"
          />
        </div>
        <fieldset>
          <legend className="text-xs text-ink-2">Etiquetas</legend>
          <div className="mt-1 flex flex-wrap gap-2">
            {tags.length === 0 && (
              <span className="text-xs text-ink-muted">Todavía no hay etiquetas.</span>
            )}
            {tags.map((tag) => (
              <label key={tag.id} className="inline-flex items-center gap-1.5 text-sm">
                <input
                  type="checkbox"
                  checked={selected.includes(tag.id)}
                  onChange={() => {
                    toggle(tag.id)
                  }}
                />
                <TagChip tag={tag} />
              </label>
            ))}
          </div>
          <div className="mt-3 flex gap-2">
            <label htmlFor="new-tag" className="sr-only">
              Nueva etiqueta
            </label>
            <input
              id="new-tag"
              value={newTag}
              maxLength={32}
              onChange={(e) => {
                setNewTag(e.target.value)
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault()
                  addTag()
                }
              }}
              placeholder="Nueva etiqueta"
              className="w-40 rounded-md border border-line bg-surface px-2 py-1 text-sm text-ink placeholder:text-ink-muted"
            />
            <button
              type="button"
              onClick={addTag}
              disabled={!newTag.trim() || create.isPending}
              className="rounded-md border border-line px-2 py-1 text-xs hover:bg-surface-2 disabled:opacity-40"
            >
              Crear
            </button>
          </div>
          {create.error && (
            <p role="alert" className="mt-1 text-xs text-down">
              {create.error.message}
            </p>
          )}
        </fieldset>
        <div className="flex items-center gap-2 md:col-span-2">
          <button
            type="submit"
            disabled={update.isPending}
            className="rounded-md border border-accent bg-accent px-3 py-1.5 text-xs font-medium text-accent-ink disabled:opacity-50"
          >
            Guardar
          </button>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-line px-3 py-1.5 text-xs hover:bg-surface-2"
          >
            Cancelar
          </button>
          {update.error && (
            <span role="alert" className="text-xs text-down">
              {update.error.message}
            </span>
          )}
        </div>
      </form>
    </Card>
  )
}

/** Filtro por etiquetas (cualquiera de las elegidas) y borrado de etiquetas. */
export function TagBar({
  tags,
  total,
  active,
  onToggle,
  onClear,
}: {
  tags: Tag[]
  total: number
  active: number[]
  onToggle: (id: number) => void
  onClear: () => void
}) {
  const remove = useDeleteTag()
  if (tags.length === 0) return null
  return (
    <div
      className="flex flex-wrap items-center gap-1.5 text-xs"
      role="group"
      aria-label="Filtrar por etiqueta"
    >
      <span className="text-ink-2">Etiquetas:</span>
      <FilterChip pressed={active.length === 0} onClick={onClear}>
        Todas ({total})
      </FilterChip>
      {tags.map((tag) => (
        <span key={tag.id} className="inline-flex items-center">
          <FilterChip
            pressed={active.includes(tag.id)}
            onClick={() => {
              onToggle(tag.id)
            }}
          >
            <span
              aria-hidden
              className="h-2 w-2 rounded-full"
              style={{ background: `var(--series-${String(tag.color)})` }}
            />
            {tag.name} ({tag.count})
          </FilterChip>
          <button
            type="button"
            aria-label={`Borrar la etiqueta ${tag.name}`}
            title="Borrar etiqueta"
            className="px-1 text-ink-muted hover:text-down"
            onClick={() => {
              if (
                window.confirm(`¿Borrar la etiqueta «${tag.name}»? Se quita de todos los tickers.`)
              ) {
                if (active.includes(tag.id)) onToggle(tag.id)
                remove.mutate(tag.id)
              }
            }}
          >
            ×
          </button>
        </span>
      ))}
    </div>
  )
}

function FilterChip({
  pressed,
  onClick,
  children,
}: {
  pressed: boolean
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      aria-pressed={pressed}
      onClick={onClick}
      className={cx(
        'inline-flex items-center gap-1 rounded-full border px-2 py-0.5',
        pressed ? 'border-accent bg-accent/10 text-ink' : 'border-line text-ink-2 hover:text-ink',
      )}
    >
      {children}
    </button>
  )
}
