import {
  AreaSeries,
  CandlestickSeries,
  ColorType,
  createChart,
  createSeriesMarkers,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  LineStyle,
  type IChartApi,
  type ISeriesApi,
  type MouseEventParams,
  type SeriesMarker,
  type SeriesMarkerShape,
  type SeriesType,
  type Time,
  type UTCTimestamp,
} from 'lightweight-charts'
import { useEffect, useMemo, useRef, useState } from 'react'

import type { ChartEvent, FibonacciLevels, PriceLevel, PriceSeries } from '../../api/client'
import { barDateFor } from '../../lib/chartEvents'
import {
  abbreviate,
  formatDate,
  formatMarketMoment,
  formatMarketTime,
  formatValue,
} from '../../lib/format'
import type { ChartColors } from '../../lib/theme-context'
import {
  INTRADAY_HIDDEN_PANES,
  marketClockSeconds,
  OVERLAYS,
  PANES,
  type ChartType,
  type PaneKey,
} from './priceChartConfig'

const MAIN_HEIGHT = 360
const PANE_HEIGHT = 120

type Point = { time: Time; value: number } | { time: Time }

function linePoints(dates: Time[], values: (number | null)[] | undefined): Point[] {
  if (!values) return []
  return dates.map((time, i) => {
    const v = values[i]
    return v === null ? { time } : { time, value: v }
  })
}

/** Llave de una barra: "AAAA-MM-DD" (diaria) o segundos (15 min). */
function timeKey(time: Time): string {
  if (typeof time !== 'object') return String(time)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${String(time.year)}-${pad(time.month)}-${pad(time.day)}`
}

/** Tramo de una barra intradía: "lunes 7 de dic, 15:45–16:00" (solo la hora si es hoy). */
function barSpan(iso: string, minutes: number): string {
  const end = new Date(Date.parse(iso) + minutes * 60_000).toISOString()
  return `${formatMarketMoment(iso)}–${formatMarketTime(end)}`
}

interface Hover {
  date: string
  time?: string | null
  open: number | null
  high: number | null
  low: number | null
  close: number
  volume: number | null
}

const NO_LEVELS: PriceLevel[] = []
const NO_EVENTS: ChartEvent[] = []

/** Forma, posición, color y letra de cada tipo de evento sobre las velas. */
interface BarMarker {
  position: 'aboveBar' | 'belowBar'
  shape: SeriesMarkerShape
  color: string
  text: string
}

function markerFor(event: ChartEvent, colors: ChartColors): BarMarker {
  switch (event.type) {
    case 'earnings':
      return { position: 'aboveBar', shape: 'circle', color: colors.series[2], text: 'R' }
    case 'filing':
      return { position: 'aboveBar', shape: 'square', color: colors.series[2], text: 'R' }
    case 'dividend':
      return { position: 'belowBar', shape: 'circle', color: colors.series[3], text: 'D' }
    case 'split':
      return { position: 'aboveBar', shape: 'square', color: colors.series[4], text: 'S' }
    case 'insider_buy':
      return { position: 'belowBar', shape: 'arrowUp', color: colors.up, text: 'I' }
    case 'insider_sell':
      return { position: 'aboveBar', shape: 'arrowDown', color: colors.down, text: 'I' }
  }
}

export function PriceChart({
  data,
  overlays,
  panes: requestedPanes,
  chartType,
  colors,
  levels = NO_LEVELS,
  fibonacci = null,
  events = NO_EVENTS,
}: {
  data: PriceSeries
  overlays: string[]
  panes: PaneKey[]
  chartType: ChartType
  colors: ChartColors
  levels?: PriceLevel[]
  fibonacci?: FibonacciLevels | null
  events?: ChartEvent[]
}) {
  const container = useRef<HTMLDivElement>(null)
  const [hover, setHover] = useState<Hover | null>(null)
  const last = data.bars.at(-1)
  const intraday = data.bar_minutes != null
  // En 1D y 1S no hay volumen confiable: ni su panel ni el OBV.
  const panes = useMemo(
    () => (intraday ? requestedPanes.filter((p) => !INTRADAY_HIDDEN_PANES.has(p)) : requestedPanes),
    [intraday, requestedPanes],
  )
  const height = MAIN_HEIGHT + panes.length * PANE_HEIGHT
  // Barras diarias: fecha "AAAA-MM-DD"; de 15 min: segundos con la hora de Nueva York.
  const times = useMemo<Time[]>(
    () => data.bars.map((b) => (b.time ? (marketClockSeconds(b.time) as UTCTimestamp) : b.date)),
    [data.bars],
  )
  const byTime = useMemo(
    () => new Map(data.bars.map((b, i) => [timeKey(times[i]), b])),
    [data.bars, times],
  )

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
      timeScale: { borderColor: colors.axis, timeVisible: intraday, secondsVisible: false },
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
        data.bars.map((b, i) => ({
          time: times[i],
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
      main.setData(data.bars.map((b, i) => ({ time: times[i], value: b.close })))
    }

    for (const level of levels) {
      const support = level.kind === 'soporte'
      main.createPriceLine({
        price: level.price,
        color: support ? colors.candleUp : colors.candleDown,
        lineWidth: 1,
        lineStyle: LineStyle.Dashed,
        axisLabelVisible: true,
        title: `${support ? 'S' : 'R'} ×${String(level.touches)}`,
      })
    }
    for (const fib of fibonacci?.levels ?? []) {
      main.createPriceLine({
        price: fib.price,
        color: colors.muted,
        lineWidth: 1,
        lineStyle: LineStyle.Dotted,
        axisLabelVisible: false,
        title: `Fib ${(fib.ratio * 100).toFixed(1)} %`,
      })
    }
    if (events.length && !intraday) {
      const placed: { time: string; marker: BarMarker }[] = []
      for (const event of events) {
        const time = barDateFor(dates, event.date)
        if (time) placed.push({ time, marker: markerFor(event, colors) })
      }
      placed.sort((a, b) => a.time.localeCompare(b.time))
      const markers: SeriesMarker<Time>[] = placed.map((p) => ({ time: p.time, ...p.marker }))
      createSeriesMarkers(main, markers)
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
      series.setData(linePoints(times, ind[key]))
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
            time: times[k],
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
            times.map((time, j) => {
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
        line.setData(linePoints(times, ind[key]))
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
      setHover(byTime.get(timeKey(param.time)) ?? null)
    }
    chart.subscribeCrosshairMove(onMove)
    return () => {
      chart.unsubscribeCrosshairMove(onMove)
      chart.remove()
    }
  }, [data, overlays, panes, chartType, colors, times, byTime, intraday, levels, fibonacci, events])

  const shown = hover ?? (last ? { ...last } : null)
  return (
    <div>
      <div className="mb-2 flex min-h-5 flex-wrap gap-x-3 text-xs text-ink-2" aria-live="polite">
        {shown && (
          <>
            <span className="font-medium text-ink">
              {shown.time ? barSpan(shown.time, data.bar_minutes ?? 15) : formatDate(shown.date)}
            </span>
            <span>A {formatValue(shown.open, 'per_share')}</span>
            <span>Máx {formatValue(shown.high, 'per_share')}</span>
            <span>Mín {formatValue(shown.low, 'per_share')}</span>
            <span>C {formatValue(shown.close, 'per_share')}</span>
            {!intraday && <span>Vol {shown.volume != null ? abbreviate(shown.volume) : '—'}</span>}
          </>
        )}
      </div>
      {intraday && data.bars.length === 0 ? (
        <p className="flex h-40 items-center justify-center text-center text-sm text-ink-2">
          Todavía no hay barras de 15 min de {data.ticker}.
        </p>
      ) : (
        <div
          ref={container}
          style={{ height }}
          className="w-full"
          role="img"
          aria-label={`Gráfica de precios de ${data.ticker} con ${String(data.bars.length)} ${intraday ? 'barras de 15 min' : 'periodos'}`}
        />
      )}
      {intraday && (
        <p className="mt-1 text-xs text-ink-muted">
          Barras de 15 min sin ajustar, en hora de Nueva York (las noches y los fines de semana no
          ocupan espacio). Se actualizan al ritmo de las cotizaciones de la lista, cada hora por
          omisión. Sin volumen: el de 15 min de Yahoo no cuadra con el del día (ver 1M o más).
        </p>
      )}
    </div>
  )
}
