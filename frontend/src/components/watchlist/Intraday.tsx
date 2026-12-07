import { useMemo } from 'react'
import { Link } from 'react-router'

import type { IntradayRange, IntradaySeries, WatchlistItem } from '../../api/client'
import { useWatchlistIntraday } from '../../api/hooks'
import { formatChange, formatMarketMoment, formatSessionDay, formatValue } from '../../lib/format'
import { useChartColors, type ChartColors } from '../../lib/theme-context'
import { EChart } from '../charts/EChart'
import { ErrorState, Loading } from '../ui'
import { Change } from '../values'
import { intradayOption } from './intradayChart'

const RANGE_TEXT: Record<IntradayRange, string> = {
  '1D': 'recorrido del día',
  '1S': 'recorrido de la semana',
}

function TickerChart({
  item,
  series,
  slots,
  range,
  colors,
}: {
  item: WatchlistItem
  series: IntradaySeries | undefined
  slots: string[]
  range: IntradayRange
  colors: ChartColors
}) {
  const option = useMemo(
    () => (series ? intradayOption(colors, slots, series, range) : null),
    [colors, slots, series, range],
  )
  const hasBars = series?.prices.some((p) => p != null) ?? false
  const change = series?.change ?? null

  return (
    <li className="min-w-0 rounded-lg border border-line p-3">
      <div className="mb-1 flex items-start justify-between gap-2">
        <div className="min-w-0">
          <Link
            to={`/empresa/${encodeURIComponent(item.ticker)}/resumen`}
            className="font-semibold text-ink hover:underline"
          >
            {item.ticker}
          </Link>
          <p className="truncate text-xs text-ink-2">{item.name}</p>
        </div>
        <div className="shrink-0 text-right text-sm tabular-nums">
          <div className="font-medium text-ink">{formatValue(series?.last, 'per_share')}</div>
          <Change value={change} className="text-xs" />
        </div>
      </div>
      {hasBars && option ? (
        <EChart
          option={option}
          height={120}
          label={`${item.ticker}: ${RANGE_TEXT[range]}, ${formatChange(change)} contra el cierre anterior`}
        />
      ) : (
        <p className="flex h-[120px] items-center justify-center text-center text-xs text-ink-2">
          Sin precios intradía todavía: llegan con la próxima actualización de cotizaciones.
        </p>
      )}
    </li>
  )
}

/** Vistas Día y Semana: una gráfica por ticker con su recorrido en barras de 15 minutos. */
export function IntradayGrid({ items, range }: { items: WatchlistItem[]; range: IntradayRange }) {
  const { data, error, isPending } = useWatchlistIntraday(range)
  const colors = useChartColors()
  const byTicker = useMemo(
    () => new Map((data?.series ?? []).map((s) => [s.ticker, s])),
    [data?.series],
  )

  if (isPending) return <Loading />
  if (error) return <ErrorState error={error} />
  if (data.sessions.length === 0) {
    return (
      <p className="py-8 text-center text-sm text-ink-2">
        Todavía no hay precios intradía. Se guardan con cada actualización de cotizaciones con el
        mercado abierto, o con «Actualizar ahora» en Cotizaciones de la lista.
      </p>
    )
  }

  const first = data.sessions[0].day
  const last = data.sessions[data.sessions.length - 1].day
  const state = data.live ? 'en curso' : 'cerrada'
  const span =
    range === '1D'
      ? `Sesión del ${formatSessionDay(last)} (${state})`
      : `Últimas ${String(data.sessions.length)} sesiones, del ${formatSessionDay(first)} al ${formatSessionDay(last)} (${state})`

  return (
    <div className="space-y-3">
      <p className="text-xs text-ink-2">
        {span}, en barras de {data.bar_minutes} min; última actualización:{' '}
        {formatMarketMoment(data.updated_at)} (hora de Nueva York). Cambio contra el cierre del{' '}
        {formatSessionDay(data.base_day)}. Cada gráfica tiene su propia escala; la línea punteada es
        ese cierre.
      </p>
      {items.length === 0 ? (
        <p className="py-8 text-center text-sm text-ink-2">Ningún ticker cumple los filtros.</p>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {items.map((item) => (
            <TickerChart
              key={item.ticker}
              item={item}
              series={byTicker.get(item.ticker)}
              slots={data.slots}
              range={range}
              colors={colors}
            />
          ))}
        </ul>
      )}
    </div>
  )
}
