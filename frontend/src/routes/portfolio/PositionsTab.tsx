import { useMemo } from 'react'

import type { Portfolio, Position } from '../../api/client'
import { usePortfolio } from '../../api/hooks'
import { DataTable } from '../../components/DataTable'
import { GlossaryLink } from '../../components/glossary'
import { EmptyPortfolio, Stat, TickerCell } from '../../components/portfolio/parts'
import { Card, ErrorState, Loading } from '../../components/ui'
import { Change, DateText, MetricOut } from '../../components/values'
import { formatQuantity, formatValue } from '../../lib/format'
import type { Column } from '../../lib/table'

const money = (v: number | null | undefined) => formatValue(v, 'per_share')

/** Ganancia en dólares y, abajo, en porcentaje. */
function Gain({ value, pct }: { value: number; pct?: number | null }) {
  return (
    <div className="whitespace-nowrap">
      <Change value={value} format="per_share" />
      {pct != null && (
        <p className="text-xs">
          <Change value={pct} />
        </p>
      )}
    </div>
  )
}

const OPEN_COLUMNS: Column<Position>[] = [
  {
    id: 'ticker',
    accessorFn: (p) => p.ticker,
    header: 'Ticker',
    sortFn: 'alphanumeric',
    cell: ({ row }) => <TickerCell ticker={row.original.ticker} name={row.original.name} />,
  },
  {
    id: 'quantity',
    accessorFn: (p) => p.quantity,
    header: 'Acciones',
    sortFn: 'basic',
    cell: ({ row }) => formatQuantity(row.original.quantity),
  },
  {
    id: 'avg_cost',
    accessorFn: (p) => p.avg_cost ?? undefined,
    header: 'Costo promedio',
    sortFn: 'basic',
    sortUndefined: 'last',
    cell: ({ row }) => money(row.original.avg_cost),
  },
  {
    id: 'price',
    accessorFn: (p) => p.price ?? undefined,
    header: 'Precio',
    sortFn: 'basic',
    sortUndefined: 'last',
    cell: ({ row }) => (
      <div className="whitespace-nowrap">
        {money(row.original.price)}
        <p className="text-xs">
          <Change value={row.original.change_1d} />
        </p>
      </div>
    ),
  },
  {
    id: 'value',
    accessorFn: (p) => p.value,
    header: 'Valor',
    sortFn: 'basic',
    cell: ({ row }) => money(row.original.value),
  },
  {
    id: 'weight',
    accessorFn: (p) => p.weight ?? 0,
    header: 'Peso',
    sortFn: 'basic',
    cell: ({ row }) => (
      <div className="min-w-16">
        {formatValue(row.original.weight, 'percent')}
        <div aria-hidden className="mt-1 h-1 rounded bg-surface-2">
          <div
            className="h-full rounded bg-accent"
            style={{ width: `${((row.original.weight ?? 0) * 100).toFixed(1)}%` }}
          />
        </div>
      </div>
    ),
  },
  {
    id: 'unrealized',
    accessorFn: (p) => p.unrealized,
    header: 'No realizada',
    sortFn: 'basic',
    cell: ({ row }) => <Gain value={row.original.unrealized} pct={row.original.unrealized_pct} />,
  },
  {
    id: 'dividends',
    accessorFn: (p) => p.dividends,
    header: 'Dividendos',
    sortFn: 'basic',
    cell: ({ row }) => money(row.original.dividends),
  },
  {
    id: 'total',
    accessorFn: (p) => p.total,
    header: 'Ganancia total',
    sortFn: 'basic',
    cell: ({ row }) => <Gain value={row.original.total} />,
  },
]

const CLOSED_COLUMNS: Column<Position>[] = [
  OPEN_COLUMNS[0],
  {
    id: 'realized',
    accessorFn: (p) => p.realized,
    header: 'Realizada',
    sortFn: 'basic',
    cell: ({ row }) => <Gain value={row.original.realized} />,
  },
  ...OPEN_COLUMNS.slice(-2),
]

const EXTRAS = {
  avg_cost: <GlossaryLink metric="avg_cost" />,
  weight: <GlossaryLink metric="weight" />,
  unrealized: <GlossaryLink metric="unrealized" />,
  realized: <GlossaryLink metric="realized" />,
  dividends: <GlossaryLink metric="portfolio_dividends" />,
  total: <GlossaryLink metric="portfolio_gain" />,
}

function Totals({
  data,
  totals: t,
}: {
  data: Portfolio
  totals: NonNullable<Portfolio['totals']>
}) {
  return (
    <dl className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
      <Stat
        label="Valor total"
        glossary="portfolio_value"
        hint={<>Aportado neto {money(t.net_contributed)}</>}
      >
        {money(t.value)}
      </Stat>
      <Stat
        label="Ganancia total"
        glossary="portfolio_gain"
        hint="Realizada, no realizada y dividendos"
      >
        <Change value={t.gain} format="per_share" />
      </Stat>
      <Stat
        label="Último día"
        hint={
          <>
            <Change value={t.day_change_pct} /> · <DateText iso={data.as_of} />
          </>
        }
      >
        <Change value={t.day_change} format="per_share" />
      </Stat>
      <Stat
        label="Rendimiento (TWR)"
        glossary="twr"
        hint={
          <>
            Anualizado <MetricOut metric={t.twr_annualized} format="percent" />
          </>
        }
      >
        <Change value={t.twr.value} />
      </Stat>
      <Stat label="Rendimiento del dinero (TIR)" glossary="xirr" hint="Anual">
        <MetricOut metric={t.xirr} format="percent" />
      </Stat>
      <Stat
        label="No realizada"
        glossary="unrealized"
        hint={
          <>
            <Change value={t.unrealized_pct} /> sobre {money(t.cost)}
          </>
        }
      >
        <Change value={t.unrealized} format="per_share" />
      </Stat>
      <Stat label="Realizada" glossary="realized" hint="Ventas menos su costo promedio">
        <Change value={t.realized} format="per_share" />
      </Stat>
      <Stat label="Dividendos" glossary="portfolio_dividends" hint="Cobrados desde el inicio">
        {money(t.dividends)}
      </Stat>
      <Stat
        label="Efectivo"
        glossary="portfolio_cash"
        hint={<>{formatValue(t.value > 0 ? t.cash / t.value : null, 'percent')} del total</>}
      >
        {money(t.cash)}
      </Stat>
      <Stat label="En acciones y ETF" hint={`${String(data.positions.length)} posiciones abiertas`}>
        {money(t.market_value)}
      </Stat>
    </dl>
  )
}

export function PositionsTab() {
  const { data, error, isPending } = usePortfolio()
  const open = useMemo(() => data?.positions ?? [], [data])
  const closed = useMemo(() => data?.closed ?? [], [data])

  if (isPending) return <Loading label="Calculando el portafolio…" />
  if (error) return <ErrorState error={error} />
  if (!data.totals) return <EmptyPortfolio />

  return (
    <div className="space-y-4">
      <Totals data={data} totals={data.totals} />
      <Card title="Posiciones abiertas">
        <DataTable
          columns={OPEN_COLUMNS}
          data={open}
          caption="Posiciones abiertas"
          empty="No tienes posiciones abiertas."
          headerExtras={EXTRAS}
        />
      </Card>
      {closed.length > 0 && (
        <Card title="Posiciones cerradas">
          <DataTable
            columns={CLOSED_COLUMNS}
            data={closed}
            caption="Posiciones cerradas"
            headerExtras={EXTRAS}
          />
        </Card>
      )}
    </div>
  )
}
