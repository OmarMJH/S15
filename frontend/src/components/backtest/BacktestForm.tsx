import { useId, useState, type ReactNode } from 'react'

import type { BacktestIn, FieldDef, ScreenFilter, Tag } from '../../api/client'
import { useScreenerMeta, useScreens, useWatchlist } from '../../api/hooks'
import {
  buildRequest,
  FREQUENCIES,
  MAX_TICKERS,
  STRATEGIES,
  UNIVERSES,
  type BacktestForm as Form,
} from '../../lib/backtest'
import { describeFilter, sameFilter } from '../../lib/screener'
import { GlossaryLink } from '../glossary'
import { Button, Segmented } from '../ui'

const INPUT =
  'mt-1 w-full rounded-md border border-line bg-surface px-2 py-1.5 text-sm text-ink placeholder:text-ink-muted'

function Field({
  id,
  label,
  hint,
  className,
  children,
}: {
  id: string
  label: ReactNode
  hint?: string
  className?: string
  children: ReactNode
}) {
  return (
    <div className={className}>
      <label htmlFor={id} className="block text-xs text-ink-2">
        {label}
      </label>
      {children}
      {hint && <p className="mt-1 text-xs text-ink-muted">{hint}</p>}
    </div>
  )
}

export function BacktestForm({
  form,
  onChange,
  onRun,
  pending,
}: {
  form: Form
  onChange: (form: Form) => void
  onRun: (body: BacktestIn) => void
  pending: boolean
}) {
  const id = useId()
  const [error, setError] = useState<string | null>(null)
  const set = (patch: Partial<Form>) => {
    setError(null)
    onChange({ ...form, ...patch })
  }

  return (
    <form
      aria-label="Estrategia"
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        const built = buildRequest(form)
        if ('error' in built) setError(built.error)
        else onRun(built.body)
      }}
    >
      <div className="flex flex-wrap items-center gap-2">
        <Segmented
          label="Estrategia"
          value={form.strategy}
          options={STRATEGIES}
          onChange={(strategy) => {
            set({ strategy })
          }}
        />
        <GlossaryLink metric={form.strategy === 'sma_cross' ? 'backtest_sma' : 'backtest_screen'} />
      </div>

      {form.strategy === 'sma_cross' ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Field id={`${id}-ticker`} label="Ticker" className="col-span-2 sm:col-span-1">
            <input
              id={`${id}-ticker`}
              value={form.ticker}
              autoCapitalize="characters"
              placeholder="NVDA"
              onChange={(e) => {
                set({ ticker: e.target.value.toUpperCase() })
              }}
              className={INPUT}
            />
          </Field>
          <Field id={`${id}-fast`} label="SMA rápida (sesiones)">
            <input
              id={`${id}-fast`}
              inputMode="numeric"
              value={form.fast}
              onChange={(e) => {
                set({ fast: e.target.value })
              }}
              className={INPUT}
            />
          </Field>
          <Field id={`${id}-slow`} label="SMA lenta (sesiones)">
            <input
              id={`${id}-slow`}
              inputMode="numeric"
              value={form.slow}
              onChange={(e) => {
                set({ slow: e.target.value })
              }}
              className={INPUT}
            />
          </Field>
        </div>
      ) : (
        <ScreenFields form={form} set={set} />
      )}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Field id={`${id}-start`} label="Desde">
          <input
            id={`${id}-start`}
            type="date"
            value={form.start}
            onChange={(e) => {
              set({ start: e.target.value })
            }}
            className={INPUT}
          />
        </Field>
        <Field id={`${id}-end`} label="Hasta">
          <input
            id={`${id}-end`}
            type="date"
            value={form.end}
            onChange={(e) => {
              set({ end: e.target.value })
            }}
            className={INPUT}
          />
        </Field>
        <Field id={`${id}-capital`} label="Capital inicial (USD)">
          <input
            id={`${id}-capital`}
            inputMode="decimal"
            value={form.capital}
            onChange={(e) => {
              set({ capital: e.target.value })
            }}
            className={INPUT}
          />
        </Field>
        <Field
          id={`${id}-cost`}
          label={
            <>
              Costo por operación (%)
              <GlossaryLink metric="backtest_cost" />
            </>
          }
        >
          <input
            id={`${id}-cost`}
            inputMode="decimal"
            value={form.cost}
            onChange={(e) => {
              set({ cost: e.target.value })
            }}
            className={INPUT}
          />
        </Field>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" variant="primary" disabled={pending}>
          {pending ? 'Corriendo…' : 'Correr backtest'}
        </Button>
        {error && (
          <span role="alert" className="text-xs text-down">
            {error}
          </span>
        )}
      </div>
    </form>
  )
}

/** Universo, definición (preset o filtro guardado), orden, N primeros y frecuencia. */
function ScreenFields({ form, set }: { form: Form; set: (patch: Partial<Form>) => void }) {
  const id = useId()
  const meta = useScreenerMeta()
  const screens = useScreens()
  const watchlist = useWatchlist()
  const groups = meta.data?.groups ?? []
  const fields = new Map<string, FieldDef>(
    groups.flatMap((g) => g.fields.map((f) => [f.key, f] as const)),
  )
  const flags = new Map((meta.data?.flags ?? []).map((f) => [f.key, f.label]))
  const tags = new Map<number, Tag>((watchlist.data?.tags ?? []).map((t) => [t.id, t]))
  const listed = watchlist.data?.items.length

  const choose = (source: string) => {
    const [kind, key] = source.split(':')
    const found =
      kind === 'preset'
        ? meta.data?.presets.find((p) => p.key === key)
        : screens.data?.find((s) => String(s.id) === key)
    if (!found) {
      set({ source: '', label: null, filters: [], sort: null })
      return
    }
    set({ source, label: found.name, filters: found.filters, sort: found.sort ?? null })
  }
  const remove = (filter: ScreenFilter) => {
    const label =
      form.label && !form.label.endsWith('(modificado)') ? `${form.label} (modificado)` : form.label
    set({ filters: form.filters.filter((f) => !sameFilter(f, filter)), label })
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <Segmented
          label="Universo"
          value={form.universe}
          options={UNIVERSES}
          onChange={(universe) => {
            set({ universe })
          }}
        />
        {form.universe === 'watchlist' && listed !== undefined && (
          <span className="text-xs text-ink-2">
            {listed === 0
              ? 'Tu lista está vacía.'
              : `${String(listed)} ticker${listed === 1 ? '' : 's'} de hoy.`}
          </span>
        )}
        <GlossaryLink metric="survivorship_bias" />
      </div>
      {form.universe === 'tickers' && (
        <Field
          id={`${id}-tickers`}
          label={`Tickers (hasta ${String(MAX_TICKERS)}, separados por comas o espacios)`}
        >
          <textarea
            id={`${id}-tickers`}
            rows={2}
            value={form.tickers}
            placeholder="AAPL, MSFT, NVDA, JPM, XOM"
            onChange={(e) => {
              set({ tickers: e.target.value })
            }}
            className={INPUT}
          />
        </Field>
      )}

      <Field
        id={`${id}-source`}
        label="Filtros"
        hint="Los filtros se arman y se guardan en el screener de la Lista; aquí se prueban."
      >
        <select
          id={`${id}-source`}
          value={form.source}
          onChange={(e) => {
            choose(e.target.value)
          }}
          className={`${INPUT} block sm:max-w-sm`}
        >
          <option value="">Elige un preset o un filtro guardado…</option>
          <optgroup label="Presets">
            {meta.data?.presets.map((p) => (
              <option key={p.key} value={`preset:${p.key}`}>
                {p.name}
              </option>
            ))}
          </optgroup>
          {screens.data && screens.data.length > 0 && (
            <optgroup label="Guardados">
              {screens.data.map((s) => (
                <option key={s.id} value={`saved:${String(s.id)}`}>
                  {s.name}
                </option>
              ))}
            </optgroup>
          )}
        </select>
      </Field>
      {form.filters.length > 0 && (
        <div
          className="flex flex-wrap items-center gap-1.5"
          role="group"
          aria-label="Filtros activos"
        >
          {form.filters.map((f) => {
            const text = describeFilter(f, fields, flags, tags)
            return (
              <span
                key={JSON.stringify(f)}
                className="inline-flex items-center gap-1 rounded-full border border-accent/50 bg-accent/10 px-2 py-0.5 text-xs text-ink"
              >
                {text}
                <button
                  type="button"
                  aria-label={`Quitar filtro ${text}`}
                  className="text-ink-muted hover:text-down"
                  onClick={() => {
                    remove(f)
                  }}
                >
                  ×
                </button>
              </span>
            )
          })}
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Field id={`${id}-sort`} label="Ordenar por" className="col-span-2">
          <div className="flex items-center gap-2">
            <select
              id={`${id}-sort`}
              value={form.sort?.field ?? ''}
              onChange={(e) => {
                const field = e.target.value
                set({ sort: field ? { field, desc: form.sort?.desc ?? false } : null })
              }}
              className={INPUT}
            >
              <option value="">Sin orden</option>
              {groups.map((g) => (
                <optgroup key={g.key} label={g.label}>
                  {g.fields.map((f) => (
                    <option key={f.key} value={f.key}>
                      {f.label}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
            <label className="mt-1 flex shrink-0 items-center gap-1.5 text-xs text-ink-2">
              <input
                type="checkbox"
                checked={form.sort?.desc ?? false}
                disabled={!form.sort}
                onChange={(e) => {
                  if (form.sort) set({ sort: { ...form.sort, desc: e.target.checked } })
                }}
              />
              Mayor primero
            </label>
          </div>
        </Field>
        <Field
          id={`${id}-top`}
          label="Quedarse con los N primeros"
          hint="Vacío: todos los que pasan."
        >
          <input
            id={`${id}-top`}
            inputMode="numeric"
            value={form.top}
            placeholder="Todos"
            onChange={(e) => {
              set({ top: e.target.value })
            }}
            className={INPUT}
          />
        </Field>
        <div className="col-span-2 sm:col-span-1">
          <span aria-hidden className="text-xs text-ink-2">
            Rebalanceo
          </span>
          <div className="mt-1">
            <Segmented
              label="Rebalanceo"
              value={form.frequency}
              options={FREQUENCIES}
              onChange={(frequency) => {
                set({ frequency })
              }}
            />
          </div>
        </div>
      </div>
    </div>
  )
}
