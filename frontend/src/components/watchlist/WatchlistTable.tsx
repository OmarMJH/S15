import type { SortingState } from '@tanstack/react-table'
import { useMemo, type ReactNode } from 'react'
import { Link } from 'react-router'

import type { FieldDef, Tag, WatchlistItem } from '../../api/client'
import type { Column } from '../../lib/table'
import { DataTable } from '../DataTable'
import { GlossaryLink } from '../glossary'
import { Sparkline } from '../indicators'
import { Change, MetricValue } from '../values'
import { TagChip } from './parts'

/** Campos que se muestran como cambio con flecha y signo (nunca solo color). */
const CHANGE_FIELDS = new Set([
  'change_1d',
  'return_1m',
  'return_3m',
  'return_6m',
  'return_ytd',
  'return_1y',
  'return_3y',
  'return_5y',
])

function fieldValue(item: WatchlistItem, key: string): number | undefined {
  const value = item.values[key]
  return value ?? undefined // undefined = N/A, va al final al ordenar
}

export function WatchlistTable({
  items,
  fields,
  tags,
  sorting,
  onSortingChange,
  onEdit,
  onRemove,
  caption = 'Lista de interés',
  empty,
  extraColumns = [],
}: {
  items: WatchlistItem[]
  fields: FieldDef[]
  tags: Tag[]
  sorting: SortingState
  onSortingChange: (sorting: SortingState) => void
  onEdit: (ticker: string) => void
  onRemove: (item: WatchlistItem) => void
  caption?: string
  empty?: ReactNode
  extraColumns?: Column<WatchlistItem>[]
}) {
  const columns = useMemo<Column<WatchlistItem>[]>(() => {
    const byId = new Map(tags.map((t) => [t.id, t]))
    return [
      {
        id: 'ticker',
        accessorFn: (row) => row.ticker,
        header: 'Ticker',
        sortFn: 'alphanumeric',
        cell: ({ row }) => (
          <div className="min-w-32">
            <Link
              to={`/empresa/${encodeURIComponent(row.original.ticker)}/resumen`}
              className="font-semibold text-accent hover:underline"
            >
              {row.original.ticker}
            </Link>
            <p className="max-w-48 truncate text-xs text-ink-2" title={row.original.name ?? ''}>
              {row.original.name ?? '—'}
            </p>
            {row.original.notes && (
              <p className="max-w-48 truncate text-xs text-ink-muted" title={row.original.notes}>
                {row.original.notes}
              </p>
            )}
            {row.original.tags.length > 0 && (
              <ul className="mt-1 flex max-w-48 flex-wrap gap-1" aria-label="Etiquetas">
                {row.original.tags.map((id) => {
                  const tag = byId.get(id)
                  return tag ? (
                    <li key={id}>
                      <TagChip tag={tag} />
                    </li>
                  ) : null
                })}
              </ul>
            )}
          </div>
        ),
      },
      ...extraColumns,
      ...fields.map((f): Column<WatchlistItem> => ({
        id: f.key,
        accessorFn: (row) => fieldValue(row, f.key),
        header: f.label,
        sortFn: 'basic',
        sortUndefined: 'last',
        cell: ({ row }) => {
          const value = row.original.values[f.key]
          const reason = row.original.na[f.key]
          if (CHANGE_FIELDS.has(f.key) && value != null) return <Change value={value} />
          return <MetricValue value={value} naReason={reason} format={f.format} />
        },
      })),
      {
        id: 'spark',
        header: '1 año',
        enableSorting: false,
        cell: ({ row }) => (
          <Sparkline
            values={row.original.spark}
            label={`Precio de ${row.original.ticker}, 1 año`}
          />
        ),
      },
      {
        id: 'sector',
        accessorFn: (row) => row.sector ?? (row.type === 'etf' ? 'ETF' : undefined),
        header: 'Sector',
        sortFn: 'alphanumeric',
        sortUndefined: 'last',
        cell: ({ row }) => (
          <span className="text-xs text-ink-2" title={row.original.industry ?? ''}>
            {row.original.sector ?? (row.original.type === 'etf' ? 'ETF' : '—')}
          </span>
        ),
      },
      {
        id: 'actions',
        header: () => <span className="sr-only">Acciones</span>,
        enableSorting: false,
        cell: ({ row }) => (
          <div className="flex flex-col items-start gap-1 text-xs">
            <button
              type="button"
              className="text-accent hover:underline"
              onClick={() => {
                onEdit(row.original.ticker)
              }}
              aria-label={`Editar ${row.original.ticker}`}
            >
              Editar
            </button>
            <button
              type="button"
              className="text-down hover:underline"
              onClick={() => {
                onRemove(row.original)
              }}
              aria-label={`Quitar ${row.original.ticker}`}
            >
              Quitar
            </button>
          </div>
        ),
      },
    ]
  }, [fields, tags, onEdit, onRemove, extraColumns])

  const headerExtras = useMemo(() => {
    const extras: Record<string, ReactNode> = {
      sector: <GlossaryLink metric="sector" />,
    }
    for (const f of fields) extras[f.key] = <GlossaryLink metric={f.key} />
    return extras
  }, [fields])

  return (
    <DataTable
      columns={columns}
      data={items}
      caption={caption}
      empty={empty}
      sorting={sorting}
      onSortingChange={onSortingChange}
      headerExtras={headerExtras}
    />
  )
}
