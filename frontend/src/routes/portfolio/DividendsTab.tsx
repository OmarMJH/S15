import { useMemo, useState } from 'react'

import type { DividendRow, DividendTicker, PortfolioDividends } from '../../api/client'
import { useDeleteTransaction, usePortfolioDividends, useSaveTransaction } from '../../api/hooks'
import { EChart } from '../../components/charts/EChart'
import { axisStyle, baseOption, type ChartOption } from '../../components/charts/options'
import { DataTable } from '../../components/DataTable'
import { GlossaryLink } from '../../components/glossary'
import { EmptyPortfolio, Stat, TickerCell } from '../../components/portfolio/parts'
import { Button, Card, ErrorState, Loading, Segmented } from '../../components/ui'
import { DateText } from '../../components/values'
import { formatDate, formatQuantity, formatValue } from '../../lib/format'
import { parseDecimal, plainNumber } from '../../lib/portfolio'
import type { Column } from '../../lib/table'
import { useChartColors, type ChartColors } from '../../lib/theme-context'

const money = (v: number | null | undefined) => formatValue(v, 'per_share')
const MONTHS_SHOWN = 36
const ROWS_SHOWN = 12

function incomeOption(
  colors: ChartColors,
  months: PortfolioDividends['months'],
  by: 'month' | 'year',
): ChartOption {
  const totals = new Map<string, number>()
  for (const m of by === 'month' ? months.slice(-MONTHS_SHOWN) : months) {
    const key = by === 'month' ? m.month : m.month.slice(0, 4)
    totals.set(key, (totals.get(key) ?? 0) + m.amount)
  }
  const base = baseOption(colors)
  return {
    ...base,
    legend: { show: false },
    grid: { left: 8, right: 16, top: 12, bottom: 8, containLabel: true },
    tooltip: { ...(base.tooltip as object), trigger: 'axis', valueFormatter: money },
    xAxis: {
      type: 'category',
      data: [...totals.keys()],
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      ...axisStyle(colors),
      axisLabel: {
        color: colors.muted,
        fontSize: 11,
        formatter: (v: number) => formatValue(v, 'currency'),
      },
    },
    series: [
      {
        name: 'Dividendos',
        type: 'bar',
        data: [...totals.values()],
        barMaxWidth: 48,
        itemStyle: { color: colors.series[0], borderRadius: [2, 2, 0, 0] },
      },
    ],
  }
}

const TICKER_COLUMNS: Column<DividendTicker>[] = [
  {
    id: 'ticker',
    accessorFn: (t) => t.ticker,
    header: 'Ticker',
    sortFn: 'alphanumeric',
    cell: ({ row }) => <TickerCell ticker={row.original.ticker} name={row.original.name} />,
  },
  {
    id: 'dps_ttm',
    accessorFn: (t) => t.dps_ttm,
    header: 'Por acción (12 meses)',
    sortFn: 'basic',
    cell: ({ row }) => money(row.original.dps_ttm),
  },
  {
    id: 'projected',
    accessorFn: (t) => t.projected,
    header: 'Proyectado (12 meses)',
    sortFn: 'basic',
    cell: ({ row: { original: t } }) => (
      <>
        {money(t.projected)}
        <p className="text-xs text-ink-muted">{formatQuantity(t.quantity)} acciones</p>
      </>
    ),
  },
  {
    id: 'yield_current',
    accessorFn: (t) => t.yield_current ?? undefined,
    header: 'Yield',
    sortFn: 'basic',
    sortUndefined: 'last',
    cell: ({ row }) => formatValue(row.original.yield_current, 'percent'),
  },
  {
    id: 'yield_on_cost',
    accessorFn: (t) => t.yield_on_cost ?? undefined,
    header: 'Yield sobre costo',
    sortFn: 'basic',
    sortUndefined: 'last',
    cell: ({ row }) => formatValue(row.original.yield_on_cost, 'percent'),
  },
  {
    id: 'last_12m',
    accessorFn: (t) => t.last_12m,
    header: 'Recibido (12 meses)',
    sortFn: 'basic',
    cell: ({ row }) => money(row.original.last_12m),
  },
  {
    id: 'received',
    accessorFn: (t) => t.received,
    header: 'Recibido en total',
    sortFn: 'basic',
    cell: ({ row }) => money(row.original.received),
  },
]

const TICKER_EXTRAS = {
  projected: <GlossaryLink metric="projected_dividends" />,
  yield_current: <GlossaryLink metric="dividend_yield" />,
  yield_on_cost: <GlossaryLink metric="yield_on_cost" />,
}

/** Monto de un dividendo: corregir el calculado, o volver a él. */
function AmountCell({ row }: { row: DividendRow }) {
  const save = useSaveTransaction()
  const remove = useDeleteTransaction()
  const [text, setText] = useState<string | null>(null)
  const what = `${row.ticker} del ${formatDate(row.date)}`
  const busy = save.isPending || remove.isPending
  const value = text === null ? null : parseDecimal(text)
  const error = save.error ?? remove.error

  if (text !== null)
    return (
      <form
        className="flex flex-wrap items-center gap-1"
        onSubmit={(e) => {
          e.preventDefault()
          if (!value) return
          save.mutate(
            { type: 'dividend', date: row.date, ticker: row.ticker, amount: value, fees: '0' },
            {
              onSuccess: () => {
                setText(null)
              },
            },
          )
        }}
      >
        <input
          autoFocus
          inputMode="decimal"
          aria-label={`Monto recibido de ${what}`}
          value={text}
          onChange={(e) => {
            setText(e.target.value)
          }}
          className="w-24 rounded-md border border-line bg-surface px-2 py-1 text-sm text-ink"
        />
        <Button type="submit" variant="primary" disabled={busy || !value}>
          Guardar
        </Button>
        <Button
          onClick={() => {
            setText(null)
          }}
        >
          Cancelar
        </Button>
        {error && (
          <p role="alert" className="w-full text-xs text-down">
            {error.message}
          </p>
        )}
      </form>
    )
  return (
    <div>
      <span className="mr-3 font-medium">{money(row.amount)}</span>
      {row.transaction_id === null ? (
        <button
          type="button"
          className="text-xs text-accent hover:underline"
          aria-label={`Corregir dividendo de ${what}`}
          onClick={() => {
            setText(plainNumber(row.amount))
          }}
        >
          Corregir
        </button>
      ) : (
        <p className="text-xs text-ink-2">
          {row.calculated === null ? (
            'Capturado a mano'
          ) : (
            <>
              Corregido; calculado {money(row.calculated)}{' '}
              <button
                type="button"
                disabled={busy}
                className="text-accent hover:underline"
                aria-label={`Restaurar el dividendo calculado de ${what}`}
                onClick={() => {
                  if (row.transaction_id !== null) remove.mutate(row.transaction_id)
                }}
              >
                Restaurar
              </button>
            </>
          )}
        </p>
      )}
      {error && (
        <p role="alert" className="text-xs text-down">
          {error.message}
        </p>
      )}
    </div>
  )
}

const ROW_COLUMNS: Column<DividendRow>[] = [
  {
    id: 'date',
    accessorFn: (r) => r.date,
    header: 'Fecha ex',
    sortFn: 'alphanumeric',
    cell: ({ row }) => (
      <span className="whitespace-nowrap">
        <DateText iso={row.original.date} />
      </span>
    ),
  },
  {
    id: 'ticker',
    accessorFn: (r) => r.ticker,
    header: 'Ticker',
    sortFn: 'alphanumeric',
    cell: ({ row }) => <TickerCell ticker={row.original.ticker} name={row.original.name} />,
  },
  {
    id: 'shares',
    accessorFn: (r) => r.shares ?? undefined,
    header: 'Acciones',
    sortFn: 'basic',
    sortUndefined: 'last',
    cell: ({ row }) => formatQuantity(row.original.shares),
  },
  {
    id: 'per_share',
    accessorFn: (r) => r.per_share ?? undefined,
    header: 'Por acción',
    sortFn: 'basic',
    sortUndefined: 'last',
    cell: ({ row }) =>
      row.original.per_share === null ? '—' : `$${formatQuantity(row.original.per_share)}`,
  },
  {
    id: 'amount',
    accessorFn: (r) => r.amount,
    header: 'Monto',
    sortFn: 'basic',
    cell: ({ row }) => <AmountCell row={row.original} />,
  },
]

const ROW_EXTRAS = { amount: <GlossaryLink metric="portfolio_dividends" /> }

export function DividendsTab() {
  const { data, error, isPending } = usePortfolioDividends()
  const colors = useChartColors()
  const [by, setBy] = useState<'month' | 'year'>('month')
  const [all, setAll] = useState(false)
  const option = useMemo(
    () => (data ? incomeOption(colors, data.months, by) : null),
    [colors, data, by],
  )
  const rows = useMemo(
    () => (all ? data?.rows : data?.rows.slice(0, ROWS_SHOWN)) ?? [],
    [all, data],
  )

  if (isPending) return <Loading label="Calculando dividendos…" />
  if (error) return <ErrorState error={error} />
  if (!data) return <EmptyPortfolio />

  return (
    <div className="space-y-4">
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
        <Stat
          label="Proyectado a 12 meses"
          glossary="projected_dividends"
          hint={`${money(data.projected_12m / 12)} al mes en promedio`}
        >
          {money(data.projected_12m)}
        </Stat>
        <Stat label="Yield" glossary="dividend_yield" hint="Proyectado / valor de las posiciones">
          {formatValue(data.yield_current, 'percent')}
        </Stat>
        <Stat label="Yield sobre costo" glossary="yield_on_cost" hint="Proyectado / costo">
          {formatValue(data.yield_on_cost, 'percent')}
        </Stat>
        <Stat label="Recibido en 12 meses" glossary="portfolio_dividends">
          {money(data.last_12m)}
        </Stat>
        <Stat label="Recibido en total" glossary="portfolio_dividends">
          {money(data.received)}
        </Stat>
      </dl>

      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-3">
        <Card
          className="lg:col-span-2"
          title="Dividendos recibidos"
          actions={
            <Segmented
              label="Agrupar dividendos"
              value={by}
              options={[
                { value: 'month', label: 'Por mes' },
                { value: 'year', label: 'Por año' },
              ]}
              onChange={setBy}
            />
          }
        >
          {option && data.months.length > 0 ? (
            <EChart
              option={option}
              height={240}
              label={`Dividendos recibidos por ${by === 'month' ? 'mes' : 'año'}`}
            />
          ) : (
            <p className="text-sm text-ink-2">Todavía no has recibido dividendos.</p>
          )}
        </Card>
        <Card title="Próximas fechas ex-dividendo">
          {data.upcoming.length > 0 ? (
            <ul className="space-y-2 text-sm">
              {data.upcoming.map((u) => (
                <li key={`${u.ticker}-${u.date}`} className="flex justify-between gap-3">
                  <span>
                    <strong className="font-semibold">{u.ticker}</strong>{' '}
                    <span className="text-ink-2">
                      <DateText iso={u.date} />
                    </span>
                  </span>
                  <span className="text-right">
                    {money(u.estimated)}
                    {u.per_share !== null && (
                      <span className="block text-xs text-ink-muted">
                        {money(u.per_share)} por acción
                      </span>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-ink-2">Ninguna de tus posiciones tiene fecha anunciada.</p>
          )}
          <p className="mt-3 text-xs text-ink-muted">
            Estimado con el último dividendo conocido. Para cobrarlo hay que tener la acción desde
            antes de la fecha ex.
          </p>
        </Card>
      </div>

      <Card title="Por posición">
        <DataTable
          columns={TICKER_COLUMNS}
          data={data.tickers}
          caption="Dividendos por posición"
          empty="Ninguna de tus posiciones abiertas paga dividendos."
          headerExtras={TICKER_EXTRAS}
        />
      </Card>

      <Card
        title={`Historial (${String(data.rows.length)})`}
        actions={
          data.rows.length > ROWS_SHOWN && (
            <Button
              onClick={() => {
                setAll(!all)
              }}
            >
              {all ? 'Ver solo los últimos' : 'Ver todos'}
            </Button>
          )
        }
      >
        <p className="mb-2 text-xs text-ink-2">
          Montos brutos según el historial de cada empresa. Si recibiste otra cantidad (por ejemplo,
          después de impuestos), corrígela aquí.
        </p>
        <DataTable
          columns={ROW_COLUMNS}
          data={rows}
          caption="Historial de dividendos"
          empty="Todavía no has recibido dividendos."
          headerExtras={ROW_EXTRAS}
        />
      </Card>
    </div>
  )
}
