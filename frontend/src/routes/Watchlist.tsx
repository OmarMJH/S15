import type { SortingState } from '@tanstack/react-table'
import { useCallback, useMemo, useState } from 'react'

import type { FieldDef, WatchlistItem } from '../api/client'
import {
  useAddToWatchlist,
  useRemoveFromWatchlist,
  useScreenerMeta,
  useWatchlist,
} from '../api/hooks'
import { GlossaryLink } from '../components/glossary'
import { TickerSearch } from '../components/search/TickerSearch'
import { Card, ErrorState, Loading } from '../components/ui'
import { DateText } from '../components/values'
import { EditPanel, JobsSummary, RefreshPanel, TagBar } from '../components/watchlist/panels'
import { WatchlistTable } from '../components/watchlist/WatchlistTable'

const DEFAULT_COLUMNS = ['price', 'change_1d', 'return_1y', 'market_cap', 'pe', 'dividend_yield']

export function Watchlist() {
  const list = useWatchlist()
  const meta = useScreenerMeta()
  const add = useAddToWatchlist()
  const remove = useRemoveFromWatchlist()
  const [tag, setTag] = useState<number | null>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const [sorting, setSorting] = useState<SortingState>([{ id: 'ticker', desc: false }])

  const fields = useMemo(() => {
    const all = new Map<string, FieldDef>(
      meta.data?.groups.flatMap((g) => g.fields.map((f) => [f.key, f] as const)) ?? [],
    )
    return DEFAULT_COLUMNS.map((k) => all.get(k)).filter((f): f is FieldDef => Boolean(f))
  }, [meta.data])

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

  const { items, tags } = list.data
  const visible = tag === null ? items : items.filter((i) => i.tags.includes(tag))
  const editItem = items.find((i) => i.ticker === editing)
  const asOf = items
    .map((i) => i.as_of)
    .filter((d): d is string => Boolean(d))
    .sort()
    .at(-1)

  return (
    <div className="space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-ink">
            Lista de interés
            <GlossaryLink entry="lista-interes" />
          </h1>
          <p className="text-sm text-ink-2">
            {items.length === 1 ? '1 ticker' : `${String(items.length)} tickers`}
            {asOf && (
              <>
                {' '}
                · datos al cierre del <DateText iso={asOf} />
              </>
            )}
            . Se actualiza sola cada día con WSL abierto.
          </p>
        </div>
        <RefreshPanel />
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

      <TagBar tags={tags} total={items.length} active={tag} onChange={setTag} />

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
        <WatchlistTable
          items={visible}
          fields={fields}
          tags={tags}
          sorting={sorting}
          onSortingChange={setSorting}
          onEdit={setEditing}
          onRemove={onRemove}
          empty={
            items.length === 0
              ? 'Tu lista está vacía. Agrega tickers con el buscador de arriba o con «Agregar a la lista» en la ficha de una empresa.'
              : 'Ningún ticker tiene esta etiqueta.'
          }
        />
      </Card>
    </div>
  )
}
