import { useId, useState } from 'react'

import type { FieldDef, Preset, SavedScreen, ScreenFilter, ScreenSort, Tag } from '../../api/client'
import { useDeleteScreen, useReplaceScreen, useSaveScreen, useScreens } from '../../api/hooks'
import { cx } from '../../lib/cx'
import {
  describeFilter,
  inValues,
  parseBound,
  QUICK_SIGNALS,
  sameFilter,
  toggleFilter,
  toggleInValue,
} from '../../lib/screener'
import { Toggle } from '../ui'

export interface ScreenState {
  filters: ScreenFilter[]
  columns: string[]
  sort: ScreenSort | null
}

/** Qué definición está aplicada: un preset, un filtro guardado o ninguna. */
export type ActiveScreen = { kind: 'preset'; key: string } | { kind: 'saved'; id: number } | null

const ZONES = ['segura', 'gris', 'peligro'] as const

export function ScreenerPanel({
  state,
  onChange,
  active,
  onActive,
  groups,
  flags,
  presets,
  tags,
  sectors,
  shown,
  total,
  onExport,
}: {
  state: ScreenState
  onChange: (state: ScreenState) => void
  active: ActiveScreen
  onActive: (active: ActiveScreen) => void
  groups: { key: string; label: string; fields: FieldDef[] }[]
  flags: { key: string; label: string }[]
  presets: Preset[]
  tags: Tag[]
  sectors: string[]
  shown: number
  total: number
  onExport: () => void
}) {
  const fields = new Map(groups.flatMap((g) => g.fields.map((f) => [f.key, f] as const)))
  const flagLabels = new Map(flags.map((f) => [f.key, f.label]))
  const tagsById = new Map(tags.map((t) => [t.id, t]))
  const setFilters = (filters: ScreenFilter[]) => {
    onChange({ ...state, filters })
  }
  const preset = active?.kind === 'preset' ? presets.find((p) => p.key === active.key) : null

  return (
    <div className="space-y-3">
      <PresetsAndSaved
        state={state}
        onChange={onChange}
        active={active}
        onActive={onActive}
        presets={presets}
      />
      {preset && <p className="text-xs text-ink-2">{preset.description}</p>}

      <div
        className="flex flex-wrap items-center gap-1.5"
        aria-label="Filtros activos"
        role="group"
      >
        <span className="text-xs text-ink-2">
          {state.filters.length === 0
            ? 'Sin filtros: se muestra toda la lista.'
            : `${String(shown)} de ${String(total)} cumplen:`}
        </span>
        {state.filters.map((f) => {
          const text = describeFilter(f, fields, flagLabels, tagsById)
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
                  setFilters(state.filters.filter((x) => !sameFilter(x, f)))
                }}
              >
                ×
              </button>
            </span>
          )
        })}
        {state.filters.length > 0 && (
          <button
            type="button"
            className="text-xs text-accent underline"
            onClick={() => {
              setFilters([])
            }}
          >
            Limpiar filtros
          </button>
        )}
      </div>

      <details className="rounded-md border border-line p-3">
        <summary className="cursor-pointer text-sm font-medium text-ink">Agregar filtros</summary>
        <div className="mt-3 space-y-3">
          <RangeForm
            groups={groups}
            onAdd={(f) => {
              setFilters([
                ...state.filters.filter((x) => !(x.kind === 'range' && x.field === f.field)),
                f,
              ])
            }}
          />
          <ChipRow label="Señales">
            {QUICK_SIGNALS.map((q) => (
              <Toggle
                key={q.id}
                label={q.label}
                checked={state.filters.some((f) => sameFilter(f, q.filter))}
                onChange={() => {
                  setFilters(toggleFilter(state.filters, q.filter))
                }}
              />
            ))}
            {flags
              .filter((f) => !QUICK_SIGNALS.some((q) => q.filter.field === f.key))
              .map((f) => {
                const filter: ScreenFilter = { kind: 'flag', field: f.key }
                return (
                  <Toggle
                    key={f.key}
                    label={f.label}
                    checked={state.filters.some((x) => sameFilter(x, filter))}
                    onChange={() => {
                      setFilters(toggleFilter(state.filters, filter))
                    }}
                  />
                )
              })}
          </ChipRow>
          {sectors.length > 0 && (
            <ChipRow label="Sector">
              {sectors.map((s) => (
                <Toggle
                  key={s}
                  label={s}
                  checked={inValues(state.filters, 'sector').includes(s)}
                  onChange={() => {
                    setFilters(toggleInValue(state.filters, 'sector', s))
                  }}
                />
              ))}
            </ChipRow>
          )}
          <ChipRow label="Zona de Altman">
            {ZONES.map((z) => (
              <Toggle
                key={z}
                label={z}
                checked={inValues(state.filters, 'altman_zone').includes(z)}
                onChange={() => {
                  setFilters(toggleInValue(state.filters, 'altman_zone', z))
                }}
              />
            ))}
          </ChipRow>
        </div>
      </details>

      <div className="flex flex-wrap items-center gap-2">
        <ColumnPicker
          groups={groups}
          columns={state.columns}
          onChange={(columns) => {
            onChange({ ...state, columns })
          }}
        />
        <button
          type="button"
          onClick={onExport}
          className="rounded-md border border-line px-2.5 py-1 text-xs hover:bg-surface-2"
        >
          Exportar CSV
        </button>
      </div>
    </div>
  )
}

function ChipRow({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label={label}>
      <span className="w-full text-xs text-ink-2 sm:w-28">{label}</span>
      {children}
    </div>
  )
}

/** Filtro de rango: métrica, mínimo y máximo (los porcentajes se escriben en %). */
function RangeForm({
  groups,
  onAdd,
}: {
  groups: { key: string; label: string; fields: FieldDef[] }[]
  onAdd: (filter: ScreenFilter) => void
}) {
  const id = useId()
  const [field, setField] = useState('')
  const [min, setMin] = useState('')
  const [max, setMax] = useState('')
  const def = groups.flatMap((g) => g.fields).find((f) => f.key === field)
  const unit = def?.format === 'percent' ? ' (%)' : ''
  const lo = def ? parseBound(min, def.format) : null
  const hi = def ? parseBound(max, def.format) : null
  const invalid = lo != null && hi != null && lo > hi

  return (
    <form
      className="flex flex-wrap items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault()
        if (!def || invalid) return
        onAdd({ kind: 'range', field: def.key, min: lo, max: hi })
        setMin('')
        setMax('')
      }}
    >
      <div>
        <label htmlFor={`${id}-field`} className="block text-xs text-ink-2">
          Métrica
        </label>
        <select
          id={`${id}-field`}
          value={field}
          onChange={(e) => {
            setField(e.target.value)
          }}
          className="mt-1 max-w-64 rounded-md border border-line bg-surface px-2 py-1 text-sm text-ink"
        >
          <option value="">Elige una métrica…</option>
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
      </div>
      {(['min', 'max'] as const).map((side) => (
        <div key={side}>
          <label htmlFor={`${id}-${side}`} className="block text-xs text-ink-2">
            {side === 'min' ? 'Mínimo' : 'Máximo'}
            {unit}
          </label>
          <input
            id={`${id}-${side}`}
            inputMode="decimal"
            value={side === 'min' ? min : max}
            onChange={(e) => {
              if (side === 'min') setMin(e.target.value)
              else setMax(e.target.value)
            }}
            className="mt-1 w-24 rounded-md border border-line bg-surface px-2 py-1 text-sm text-ink"
          />
        </div>
      ))}
      <button
        type="submit"
        disabled={!def || (lo == null && hi == null) || invalid}
        className="rounded-md border border-line px-2.5 py-1 text-xs hover:bg-surface-2 disabled:opacity-40"
      >
        Agregar filtro
      </button>
      {invalid && <span className="text-xs text-down">El mínimo es mayor que el máximo.</span>}
    </form>
  )
}

function ColumnPicker({
  groups,
  columns,
  onChange,
}: {
  groups: { key: string; label: string; fields: FieldDef[] }[]
  columns: string[]
  onChange: (columns: string[]) => void
}) {
  return (
    <details className="relative">
      <summary className="cursor-pointer rounded-md border border-line px-2.5 py-1 text-xs hover:bg-surface-2">
        Columnas ({columns.length})
      </summary>
      <div className="absolute z-20 mt-1 max-h-96 w-72 overflow-auto rounded-md border border-line bg-surface p-3 shadow-lg">
        {groups.map((g) => (
          <fieldset key={g.key} className="mb-2">
            <legend className="text-xs font-medium text-ink-2">{g.label}</legend>
            {g.fields.map((f) => (
              <label key={f.key} className="flex items-center gap-2 py-0.5 text-sm">
                <input
                  type="checkbox"
                  checked={columns.includes(f.key)}
                  onChange={() => {
                    onChange(
                      columns.includes(f.key)
                        ? columns.filter((c) => c !== f.key)
                        : [...columns, f.key],
                    )
                  }}
                />
                {f.label}
              </label>
            ))}
          </fieldset>
        ))}
      </div>
    </details>
  )
}

function PresetsAndSaved({
  state,
  onChange,
  active,
  onActive,
  presets,
}: {
  state: ScreenState
  onChange: (state: ScreenState) => void
  active: ActiveScreen
  onActive: (active: ActiveScreen) => void
  presets: Preset[]
}) {
  const screens = useScreens()
  const save = useSaveScreen()
  const replace = useReplaceScreen()
  const remove = useDeleteScreen()
  const [naming, setNaming] = useState(false)
  const [name, setName] = useState('')
  const saved = active?.kind === 'saved' ? screens.data?.find((s) => s.id === active.id) : null
  const error = save.error ?? replace.error ?? remove.error

  const apply = (def: { filters: ScreenFilter[]; columns: string[]; sort?: ScreenSort | null }) => {
    onChange({ filters: def.filters, columns: def.columns, sort: def.sort ?? null })
  }
  const body = (screenName: string) => ({ name: screenName, ...state })

  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Presets">
        <span className="text-xs text-ink-2">Presets:</span>
        {presets.map((p) => (
          <button
            key={p.key}
            type="button"
            title={p.description}
            aria-pressed={active?.kind === 'preset' && active.key === p.key}
            onClick={() => {
              apply(p)
              onActive({ kind: 'preset', key: p.key })
            }}
            className={cx(
              'rounded-full border px-2.5 py-0.5 text-xs',
              active?.kind === 'preset' && active.key === p.key
                ? 'border-accent bg-accent/10 text-ink'
                : 'border-line text-ink-2 hover:text-ink',
            )}
          >
            {p.name}
          </button>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        <label htmlFor="saved-screens" className="text-xs text-ink-2">
          Guardados:
        </label>
        <select
          id="saved-screens"
          value={saved ? String(saved.id) : ''}
          onChange={(e) => {
            const found = screens.data?.find((s) => String(s.id) === e.target.value)
            if (found) {
              apply(found)
              onActive({ kind: 'saved', id: found.id })
            } else onActive(null)
          }}
          className="rounded-md border border-line bg-surface px-2 py-1 text-xs text-ink"
        >
          <option value="">{screens.data?.length ? 'Elige…' : 'Ninguno todavía'}</option>
          {screens.data?.map((s: SavedScreen) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
        {saved && (
          <>
            <button
              type="button"
              className="text-xs text-accent underline"
              onClick={() => {
                replace.mutate({ id: saved.id, ...body(saved.name) })
              }}
            >
              Actualizar «{saved.name}»
            </button>
            <button
              type="button"
              className="text-xs text-down underline"
              onClick={() => {
                if (window.confirm(`¿Borrar el filtro «${saved.name}»?`)) {
                  remove.mutate(saved.id)
                  onActive(null)
                }
              }}
            >
              Borrar
            </button>
          </>
        )}
        {naming ? (
          <form
            className="flex items-center gap-1"
            onSubmit={(e) => {
              e.preventDefault()
              if (!name.trim()) return
              save.mutate(body(name), {
                onSuccess: (s) => {
                  onActive({ kind: 'saved', id: s.id })
                  setNaming(false)
                  setName('')
                },
              })
            }}
          >
            <label htmlFor="screen-name" className="sr-only">
              Nombre del filtro
            </label>
            <input
              id="screen-name"
              autoFocus
              value={name}
              maxLength={64}
              placeholder="Nombre del filtro"
              onChange={(e) => {
                setName(e.target.value)
              }}
              className="w-40 rounded-md border border-line bg-surface px-2 py-1 text-xs text-ink"
            />
            <button
              type="submit"
              className="rounded-md border border-line px-2 py-1 text-xs hover:bg-surface-2"
            >
              Guardar
            </button>
            <button
              type="button"
              className="text-xs text-ink-2 underline"
              onClick={() => {
                setNaming(false)
              }}
            >
              Cancelar
            </button>
          </form>
        ) : (
          <button
            type="button"
            className="rounded-md border border-line px-2 py-1 text-xs hover:bg-surface-2"
            onClick={() => {
              setNaming(true)
            }}
          >
            Guardar como…
          </button>
        )}
        {error && (
          <span role="alert" className="text-xs text-down">
            {error.message}
          </span>
        )}
      </div>
    </div>
  )
}
