import { useCallback, useMemo, useState } from 'react'

import type { Transaction } from '../../api/client'
import { useDeleteTransaction, useTransactions, useWatchlist } from '../../api/hooks'
import { DataTable } from '../../components/DataTable'
import { GlossaryLink } from '../../components/glossary'
import { ImportPanel } from '../../components/portfolio/ImportPanel'
import { TickerCell } from '../../components/portfolio/parts'
import { TransactionForm } from '../../components/portfolio/TransactionForm'
import { Button, Card, ErrorState, Loading } from '../../components/ui'
import { Change, DateText } from '../../components/values'
import { downloadCsv } from '../../lib/download'
import { formatDate, formatQuantity, formatValue } from '../../lib/format'
import { todayIso, transactionsToCsv, TYPE_LABELS } from '../../lib/portfolio'
import type { Column } from '../../lib/table'

const money = (v: number | null | undefined) => formatValue(v, 'per_share')

function columns(
  onEdit: (t: Transaction) => void,
  onDelete: (t: Transaction) => void,
): Column<Transaction>[] {
  return [
    {
      id: 'date',
      accessorFn: (t) => t.date,
      header: 'Fecha',
      sortFn: 'alphanumeric',
      cell: ({ row }) => (
        <span className="whitespace-nowrap">
          <DateText iso={row.original.date} />
        </span>
      ),
    },
    {
      id: 'type',
      accessorFn: (t) => TYPE_LABELS[t.type],
      header: 'Tipo',
      sortFn: 'alphanumeric',
    },
    {
      id: 'ticker',
      accessorFn: (t) => t.ticker ?? undefined,
      header: 'Ticker',
      sortFn: 'alphanumeric',
      sortUndefined: 'last',
      cell: ({ row }) =>
        row.original.ticker ? (
          <TickerCell ticker={row.original.ticker} name={row.original.name} />
        ) : (
          '—'
        ),
    },
    {
      id: 'quantity',
      accessorFn: (t) => t.quantity ?? undefined,
      header: 'Cantidad',
      sortFn: 'basic',
      sortUndefined: 'last',
      cell: ({ row: { original: t } }) => (
        <>
          {formatQuantity(t.quantity)}
          {t.quantity !== null && t.split_factor !== 1 && (
            <p className="text-xs whitespace-nowrap text-ink-muted" title="Ajustada por splits">
              = {formatQuantity(t.quantity * t.split_factor)} de hoy
            </p>
          )}
        </>
      ),
    },
    {
      id: 'price',
      accessorFn: (t) => t.price ?? undefined,
      header: 'Precio',
      sortFn: 'basic',
      sortUndefined: 'last',
      cell: ({ row: { original: t } }) => (
        <>
          {money(t.price)}
          {t.warning && (
            <p className="max-w-56 text-xs text-warn">
              <span aria-hidden>⚠</span> {t.warning}
            </p>
          )}
        </>
      ),
    },
    {
      id: 'fees',
      accessorFn: (t) => t.fees,
      header: 'Comisión',
      sortFn: 'basic',
      cell: ({ row }) => (row.original.fees > 0 ? money(row.original.fees) : '—'),
    },
    {
      id: 'cash',
      accessorFn: (t) => t.cash,
      header: 'Efectivo',
      sortFn: 'basic',
      cell: ({ row: { original: t } }) => (
        <span className="whitespace-nowrap">
          {t.cash > 0 ? '+' : ''}
          {money(t.cash)}
        </span>
      ),
    },
    {
      id: 'realized',
      accessorFn: (t) => t.realized ?? undefined,
      header: 'Realizada',
      sortFn: 'basic',
      sortUndefined: 'last',
      cell: ({ row }) => (
        <span className="whitespace-nowrap">
          <Change value={row.original.realized} format="per_share" />
        </span>
      ),
    },
    {
      id: 'notes',
      header: 'Notas',
      enableSorting: false,
      cell: ({ row }) => (
        <p className="max-w-40 truncate text-xs text-ink-2" title={row.original.notes ?? ''}>
          {row.original.notes ?? ''}
        </p>
      ),
    },
    {
      id: 'actions',
      header: () => <span className="sr-only">Acciones</span>,
      enableSorting: false,
      cell: ({ row: { original: t } }) => {
        const what = `${TYPE_LABELS[t.type]} ${t.ticker ?? ''} del ${formatDate(t.date)}`
        return (
          <div className="flex flex-col items-start gap-1 text-xs">
            <button
              type="button"
              className="text-accent hover:underline"
              aria-label={`Editar ${what}`}
              onClick={() => {
                onEdit(t)
              }}
            >
              Editar
            </button>
            <button
              type="button"
              className="text-down hover:underline"
              aria-label={`Borrar ${what}`}
              onClick={() => {
                onDelete(t)
              }}
            >
              Borrar
            </button>
          </div>
        )
      },
    },
  ]
}

const EXTRAS = { realized: <GlossaryLink metric="realized" /> }

export function TransactionsTab() {
  const { data, error, isPending } = useTransactions()
  const watchlist = useWatchlist()
  const { mutate: remove, error: removeError } = useDeleteTransaction()
  const [editing, setEditing] = useState<Transaction | null>(null)
  const [importing, setImporting] = useState(false)

  const tickers = useMemo(
    () =>
      [
        ...new Set([
          ...(data ?? []).map((t) => t.ticker).filter((t): t is string => t !== null),
          ...(watchlist.data?.items ?? []).map((i) => i.ticker),
        ]),
      ].sort(),
    [data, watchlist.data],
  )
  const onDelete = useCallback(
    (t: Transaction) => {
      const what = `${TYPE_LABELS[t.type].toLowerCase()}${t.ticker ? ` de ${t.ticker}` : ''}`
      if (!window.confirm(`¿Borrar ${what} del ${formatDate(t.date)}?`)) return
      setEditing((e) => (e?.id === t.id ? null : e))
      remove(t.id)
    },
    [remove],
  )
  const cols = useMemo(() => columns(setEditing, onDelete), [onDelete])

  if (isPending) return <Loading label="Cargando transacciones…" />
  if (error) return <ErrorState error={error} />

  return (
    <div className="space-y-4">
      {editing ? (
        <Card title={`Corregir: ${TYPE_LABELS[editing.type]} del ${formatDate(editing.date)}`}>
          <TransactionForm
            key={editing.id}
            initial={editing}
            tickers={tickers}
            onDone={() => {
              setEditing(null)
            }}
          />
        </Card>
      ) : importing ? (
        <Card title="Importar transacciones de un CSV">
          <ImportPanel
            onClose={() => {
              setImporting(false)
            }}
          />
        </Card>
      ) : (
        <Card
          title="Nueva transacción"
          actions={
            <Button
              onClick={() => {
                setImporting(true)
              }}
            >
              Importar CSV
            </Button>
          }
        >
          <TransactionForm tickers={tickers} />
        </Card>
      )}
      {removeError && (
        <p role="alert" className="text-sm text-down">
          {removeError.message}
        </p>
      )}
      <Card
        title={`Transacciones (${String(data.length)})`}
        actions={
          data.length > 0 && (
            <Button
              onClick={() => {
                downloadCsv(transactionsToCsv(data), `portafolio-${todayIso()}.csv`)
              }}
            >
              Exportar CSV
            </Button>
          )
        }
      >
        <DataTable
          columns={cols}
          data={data}
          caption="Transacciones del portafolio"
          empty="Todavía no hay transacciones."
          headerExtras={EXTRAS}
        />
      </Card>
    </div>
  )
}
