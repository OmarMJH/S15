import type { SortingState } from '@tanstack/react-table'
import { useCallback, useMemo, useState } from 'react'

import type { FieldDef, ScreenFilter, WatchlistItem } from '../api/client'
import {
  useAddToWatchlist,
  useRemoveFromWatchlist,
  useScreenerMeta,
  useWatchlist,
} from '../api/hooks'
import { GlossaryLink } from '../components/glossary'
import { TickerSearch } from '../components/search/TickerSearch'
import { Card, ErrorState, Loading, Segmented } from '../components/ui'
import { DateText } from '../components/values'
import {
  EditPanel,
  JobsSummary,
  QuoteIntervalControl,
  RefreshPanel,
  TagBar,
} from '../components/watchlist/panels'
import {
  ScreenerPanel,
  type ActiveScreen,
  type ScreenState,
} from '../components/watchlist/ScreenerPanel'
import { IntradayGrid } from '../components/watchlist/Intraday'
import { WatchlistTreemap } from '../components/watchlist/Treemap'
import { WatchlistTable } from '../components/watchlist/WatchlistTable'
import { downloadCsv } from '../lib/download'
import { formatMarketMoment } from '../lib/format'
import { applyFilters, inValues, sortItems, toCsv, toggleInValue } from '../lib/screener'

const DEFAULT_SCREEN: ScreenState = {
  filters: [],
  columns: ['price', 'change_1d', 'return_1y', 'market_cap', 'pe', 'dividend_yield', 'piotroski'],
  sort: { field: 'ticker', desc: false },
}

type View = 'tabla' | 'mapa' | 'dia' | 'semana'

export function Watchlist() {
  const list = useWatchlist()
  const meta = useScreenerMeta()
  const add = useAddToWatchlist()
  const remove = useRemoveFromWatchlist()
  const [screen, setScreen] = useState<ScreenState>(DEFAULT_SCREEN)
  const [active, setActive] = useState<ActiveScreen>(null)
  const [view, setView] = useState<View>('tabla')
  const [editing, setEditing] = useState<string | null>(null)

  const fieldMap = useMemo(
    () =>
      new Map<string, FieldDef>(
        meta.data?.groups.flatMap((g) => g.fields.map((f) => [f.key, f] as const)) ?? [],
      ),
    [meta.data],
  )
  const columns = useMemo(
    () => screen.columns.map((k) => fieldMap.get(k)).filter((f): f is FieldDef => Boolean(f)),
    [screen.columns, fieldMap],
  )
  const sorting = useMemo<SortingState>(
    () => (screen.sort ? [{ id: screen.sort.field, desc: screen.sort.desc }] : []),
    [screen.sort],
  )
  const items = list.data?.items
  const filtered = useMemo(() => applyFilters(items ?? [], screen.filters), [items, screen.filters])
  const sectors = useMemo(
    () => [...new Set((items ?? []).map((i) => i.sector).filter((s): s is string => !!s))].sort(),
    [items],
  )

  const setFilters = useCallback((filters: ScreenFilter[]) => {
    setScreen((s) => ({ ...s, filters }))
  }, [])
  const onRemove = useCallback(
    (item: WatchlistItem) => {
      if (window.confirm(`¿Quitar ${item.ticker} de la lista? Se pierden sus notas y etiquetas.`)) {
        if (editing === item.ticker) setEditing(null)
        remove.mutate(item.ticker)
      }
    },
    [editing, remove],
  )

  if (list.isPending || meta.isPending) return <Loading label="Cargando la lista…" />
  if (list.error) return <ErrorState error={list.error} />
  if (meta.error) return <ErrorState error={meta.error} />

  const { tags } = list.data
  const all = list.data.items
  const editItem = all.find((i) => i.ticker === editing)
  const asOf = all
    .map((i) => i.as_of)
    .filter((d): d is string => Boolean(d))
    .sort()
    .at(-1)
  // Con el mercado abierto, los precios vienen de la última cotización (job de cotizaciones).
  const quoted = all.filter((i) => i.quote_at)
  const quoteAt = quoted
    .map((i) => i.quote_at)
    .filter((d): d is string => Boolean(d))
    .sort()
    .at(-1)
  const atClose = all.filter((i) => !i.quote_at && i.as_of)
  const closeAsOf = atClose
    .map((i) => i.as_of)
    .filter((d): d is string => Boolean(d))
    .sort()
    .at(-1)
  const activeTags = inValues(screen.filters, 'tags').map(Number)

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-ink">
            Lista de interés
            <GlossaryLink entry="lista-interes" />
          </h1>
          <p className="text-sm text-ink-2">
            {all.length === 1 ? '1 ticker' : `${String(all.length)} tickers`}
            {quoteAt ? (
              <>
                {' '}
                · precios de las {formatMarketMoment(quoteAt)} (hora de Nueva York)
                {closeAsOf && (
                  <>
                    {'; '}
                    {atClose.length === 1 ? '1 ticker' : `${String(atClose.length)} tickers`} al
                    cierre del <DateText iso={closeAsOf} />
                  </>
                )}
              </>
            ) : (
              asOf && (
                <>
                  {' '}
                  · datos al cierre del <DateText iso={asOf} />
                </>
              )
            )}
            . Fundamentales, analistas y noticias se actualizan una vez al día.
          </p>
        </div>
        <div className="flex flex-wrap items-start justify-end gap-4">
          <QuoteIntervalControl />
          <RefreshPanel />
        </div>
      </header>

      <Card>
        <JobsSummary />
      </Card>

      <div className="flex flex-wrap items-center gap-3">
        <div className="w-full sm:w-96">
          <TickerSearch
            label="Agregar ticker a la lista"
            placeholder="Agregar ticker (ej. AAPL, Coca-Cola)"
            disabled={add.isPending}
            onSelect={(ticker) => {
              add.mutate({ ticker, tags: [] })
            }}
          />
        </div>
        <p className="text-xs text-ink-2" aria-live="polite">
          {add.isPending && 'Agregando… la primera vez se descarga el historial (unos segundos).'}
          {add.isSuccess && `${add.data.ticker} está en la lista.`}
          {add.error && <span className="text-down">{add.error.message}</span>}
        </p>
      </div>

      <TagBar
        tags={tags}
        total={all.length}
        active={activeTags}
        onToggle={(id) => {
          setFilters(toggleInValue(screen.filters, 'tags', String(id)))
        }}
        onClear={() => {
          setFilters(screen.filters.filter((f) => !(f.kind === 'in' && f.field === 'tags')))
        }}
      />

      {all.length > 0 && (
        <Card
          title={
            <>
              Screener
              <GlossaryLink entry="screener" />
            </>
          }
          actions={
            <Segmented<View>
              label="Vista"
              value={view}
              options={[
                { value: 'tabla', label: 'Tabla' },
                { value: 'mapa', label: 'Mapa' },
                { value: 'dia', label: 'Día' },
                { value: 'semana', label: 'Semana' },
              ]}
              onChange={setView}
            />
          }
        >
          <ScreenerPanel
            state={screen}
            onChange={(next) => {
              setScreen(next)
            }}
            active={active}
            onActive={setActive}
            groups={meta.data.groups}
            flags={meta.data.flags}
            presets={meta.data.presets}
            tags={tags}
            sectors={sectors}
            shown={filtered.length}
            total={all.length}
            onExport={() => {
              const date = asOf ?? new Date().toISOString().slice(0, 10)
              downloadCsv(toCsv(sortItems(filtered, screen.sort), columns), `lista-${date}.csv`)
            }}
          />
        </Card>
      )}

      {editItem && (
        <EditPanel
          key={editItem.ticker}
          item={editItem}
          tags={tags}
          onClose={() => {
            setEditing(null)
          }}
        />
      )}

      <Card>
        {view === 'mapa' && all.length > 0 ? (
          <WatchlistTreemap items={filtered} />
        ) : (view === 'dia' || view === 'semana') && all.length > 0 ? (
          <IntradayGrid
            items={sortItems(filtered, screen.sort)}
            range={view === 'dia' ? '1D' : '1S'}
          />
        ) : (
          <WatchlistTable
            items={filtered}
            fields={columns}
            tags={tags}
            sorting={sorting}
            onSortingChange={(s) => {
              setScreen((prev) => ({
                ...prev,
                sort: s[0] ? { field: s[0].id, desc: s[0].desc } : null,
              }))
            }}
            onEdit={setEditing}
            onRemove={onRemove}
            empty={
              all.length === 0
                ? 'Tu lista está vacía. Agrega tickers con el buscador de arriba o con «Agregar a la lista» en la ficha de una empresa.'
                : 'Ningún ticker cumple los filtros.'
            }
          />
        )}
      </Card>
    </div>
  )
}
