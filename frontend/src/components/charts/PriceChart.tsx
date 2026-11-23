import {
  AreaSeries,
  CandlestickSeries,
  ColorType,
  createChart,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  type IChartApi,
  type ISeriesApi,
  type MouseEventParams,
  type SeriesType,
  type Time,
} from 'lightweight-charts'
import { useEffect, useMemo, useRef, useState } from 'react'

import type { PriceSeries } from '../../api/client'
import { abbreviate, formatDate, formatValue } from '../../lib/format'
import type { ChartColors } from '../../lib/theme-context'
import { OVERLAYS, PANES, type ChartType, type PaneKey } from './priceChartConfig'

const MAIN_HEIGHT = 360
const PANE_HEIGHT = 120

type Point = { time: Time; value: number } | { time: Time }

function linePoints(dates: string[], values: (number | null)[] | undefined): Point[] {
  if (!values) return []
  return dates.map((time, i) => {
    const v = values[i]
    return v === null ? { time } : { time, value: v }
  })
}

interface Hover {
  date: string
  open: number | null
  high: number | null
  low: number | null
  close: number
  volume: number | null
}

export function PriceChart({
  data,
  overlays,
  panes,
  chartType,
  colors,
}: {
  data: PriceSeries
  overlays: string[]
  panes: PaneKey[]
  chartType: ChartType
  colors: ChartColors
}) {
  const container = useRef<HTMLDivElement>(null)
  const [hover, setHover] = useState<Hover | null>(null)
  const last = data.bars.at(-1)
  const height = MAIN_HEIGHT + panes.length * PANE_HEIGHT

  const byDate = useMemo(() => new Map(data.bars.map((b) => [b.date, b])), [data.bars])

  useEffect(() => {
    const el = container.current
    if (!el) return
    const chart: IChartApi = createChart(el, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: colors.surface },
        textColor: colors.muted,
        fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif',
        attributionLogo: true,
        panes: { separatorColor: colors.grid, separatorHoverColor: colors.axis },
      },
      grid: { vertLines: { color: colors.grid }, horzLines: { color: colors.grid } },
      rightPriceScale: { borderColor: colors.axis },
      timeScale: { borderColor: colors.axis },
      crosshair: { mode: CrosshairMode.Normal },
      localization: { locale: 'es-MX' },
    })
    const dates = data.bars.map((b) => b.date)
    const ind = data.indicators

    let main: ISeriesApi<SeriesType>
    if (chartType === 'candles') {
      main = chart.addSeries(CandlestickSeries, {
        upColor: colors.candleUp,
        downColor: colors.candleDown,
        wickUpColor: colors.candleUp,
        wickDownColor: colors.candleDown,
        borderVisible: false,
      })
      main.setData(
        data.bars.map((b) => ({
          time: b.date,
          open: b.open ?? b.close,
          high: b.high ?? b.close,
          low: b.low ?? b.close,
          close: b.close,
        })),
      )
    } else {
      const options = { color: colors.series[0], lineWidth: 2 as const, priceLineVisible: false }
      main =
        chartType === 'area'
          ? chart.addSeries(AreaSeries, {
              lineColor: colors.series[0],
              topColor: `${colors.series[0]}55`,
              bottomColor: `${colors.series[0]}05`,
              lineWidth: 2,
              priceLineVisible: false,
            })
          : chart.addSeries(LineSeries, options)
      main.setData(data.bars.map((b) => ({ time: b.date, value: b.close })))
    }

    for (const key of overlays) {
      const spec = OVERLAYS[key]
      if (!(key in ind)) continue
      const isBand = key.startsWith('bb_')
      const series = chart.addSeries(LineSeries, {
        color: colors.series[spec.color],
        lineWidth: isBand ? 1 : 2,
        lineStyle: isBand && key !== 'bb_middle' ? LineStyle.Dashed : LineStyle.Solid,
        priceLineVisible: false,
        lastValueVisible: false,
        crosshairMarkerVisible: false,
      })
      series.setData(linePoints(dates, ind[key]))
    }

    panes.forEach((pane, i) => {
      const paneIndex = i + 1
      if (pane === 'volume') {
        const volume = chart.addSeries(
          HistogramSeries,
          { priceFormat: { type: 'volume' }, priceLineVisible: false, lastValueVisible: false },
          paneIndex,
        )
        volume.setData(
          data.bars.map((b, k) => ({
            time: b.date,
            value: b.volume ?? 0,
            color:
              k > 0 && b.close < data.bars[k - 1].close
                ? `${colors.candleDown}99`
                : `${colors.candleUp}99`,
          })),
        )
        return
      }
      const keys = PANES[pane].series
      keys.forEach((key, k) => {
        if (key === 'macd_hist') {
          const hist = chart.addSeries(
            HistogramSeries,
            { priceLineVisible: false, lastValueVisible: false },
            paneIndex,
          )
          hist.setData(
            dates.map((time, j) => {
              const v = key in ind ? ind[key][j] : null
              return v === null
                ? { time }
                : {
                    time,
                    value: v,
                    color: v >= 0 ? `${colors.candleUp}99` : `${colors.candleDown}99`,
                  }
            }),
          )
          return
        }
        const line = chart.addSeries(
          LineSeries,
          {
            color: colors.series[k],
            lineWidth: 2,
            priceLineVisible: false,
            lastValueVisible: k === 0,
          },
          paneIndex,
        )
        line.setData(linePoints(dates, ind[key]))
        if (k === 0 && (pane === 'rsi' || pane === 'stochastic')) {
          const [lo, hi] = pane === 'rsi' ? [30, 70] : [20, 80]
          for (const price of [lo, hi]) {
            line.createPriceLine({
              price,
              color: colors.axis,
              lineWidth: 1,
              lineStyle: LineStyle.Dashed,
              axisLabelVisible: true,
              title: '',
            })
          }
        }
      })
    })
    // Proporciones (con autoSize la altura en px aún no se conoce al crear la gráfica).
    chart.panes().forEach((p, i) => {
      p.setStretchFactor(i === 0 ? MAIN_HEIGHT : PANE_HEIGHT)
    })
    chart.timeScale().fitContent()

    const onMove = (param: MouseEventParams) => {
      if (!param.time) {
        setHover(null)
        return
      }
      const bar = typeof param.time === 'string' ? byDate.get(param.time) : undefined
      setHover(bar ? { ...bar } : null)
    }
    chart.subscribeCrosshairMove(onMove)
    return () => {
      chart.unsubscribeCrosshairMove(onMove)
      chart.remove()
    }
  }, [data, overlays, panes, chartType, colors, byDate])

  const shown = hover ?? (last ? { ...last } : null)
  return (
    <div>
      <div className="mb-2 flex min-h-5 flex-wrap gap-x-3 text-xs text-ink-2" aria-live="polite">
        {shown && (
          <>
            <span className="font-medium text-ink">{formatDate(shown.date)}</span>
            <span>A {formatValue(shown.open, 'per_share')}</span>
            <span>Máx {formatValue(shown.high, 'per_share')}</span>
            <span>Mín {formatValue(shown.low, 'per_share')}</span>
            <span>C {formatValue(shown.close, 'per_share')}</span>
            <span>Vol {shown.volume != null ? abbreviate(shown.volume) : '—'}</span>
          </>
        )}
      </div>
      <div
        ref={container}
        style={{ height }}
        className="w-full"
        role="img"
        aria-label={`Gráfica de precios de ${data.ticker} con ${String(data.bars.length)} periodos`}
      />
    </div>
  )
}
