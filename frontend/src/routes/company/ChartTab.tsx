import { useMemo, useState } from 'react'
import { Link } from 'react-router'

import type { ChartEvent, Interval, PriceRange, PriceSeries } from '../../api/client'
import { useChartEvents, usePrices } from '../../api/hooks'
import { PriceChart } from '../../components/charts/PriceChart'
import {
  OVERLAYS,
  PANES,
  INTRADAY_HIDDEN_PANES,
  isIntradayRange,
  RANGES,
  type ChartType,
  type PaneKey,
} from '../../components/charts/priceChartConfig'
import { GlossaryLink } from '../../components/glossary'
import { SignalBadge } from '../../components/indicators'
import { Card, ErrorState, Loading, Notices, Segmented, Toggle } from '../../components/ui'
import { Sources } from '../../components/values'
import { EVENT_GROUPS, type EventGroup } from '../../lib/chartEvents'
import { formatDate, formatValue } from '../../lib/format'
import { glossaryHref, sectionAnchor } from '../../lib/glossary'
import { useChartColors } from '../../lib/theme-context'
import { useTicker } from '../useTicker'

/** Toggle de superpuesto → claves de serie que dibuja y nombre del indicador en la API. */
const OVERLAY_TOGGLES: { id: string; label: string; keys: string[]; request: string }[] = [
  { id: 'sma_20', label: 'SMA 20', keys: ['sma_20'], request: 'sma_20' },
  { id: 'sma_50', label: 'SMA 50', keys: ['sma_50'], request: 'sma_50' },
  { id: 'sma_200', label: 'SMA 200', keys: ['sma_200'], request: 'sma_200' },
  { id: 'ema_12', label: 'EMA 12', keys: ['ema_12'], request: 'ema_12' },
  { id: 'ema_26', label: 'EMA 26', keys: ['ema_26'], request: 'ema_26' },
  {
    id: 'bollinger',
    label: 'Bollinger (20, 2)',
    keys: ['bb_upper', 'bb_middle', 'bb_lower'],
    request: 'bollinger',
  },
]
const PANE_REQUEST: Record<PaneKey, string | null> = {
  volume: null,
  rsi: 'rsi_14',
  macd: 'macd',
  stochastic: 'stochastic',
  adx: 'adx',
  obv: 'obv',
  atr: 'atr_14',
}
const INTERVALS: { value: Interval; label: string }[] = [
  { value: 'D', label: 'Diario' },
  { value: 'W', label: 'Semanal' },
  { value: 'M', label: 'Mensual' },
]
const TYPES: { value: ChartType; label: string }[] = [
  { value: 'candles', label: 'Velas' },
  { value: 'line', label: 'Línea' },
  { value: 'area', label: 'Área' },
]

const LEVEL_TOGGLES: { id: string; label: string }[] = [
  { id: 'sr', label: 'Soportes y resistencias' },
  { id: 'fibonacci', label: 'Fibonacci' },
]
const MARKER_LEGEND: Record<ChartEvent['type'], string> = {
  earnings: '● R',
  filing: '■ R',
  dividend: '● D',
  split: '■ S',
  insider_buy: '▲ I',
  insider_sell: '▼ I',
}

/** Lo que dibujan los niveles y los marcadores, en texto (el canvas no lo lee un lector). */
function ChartNotes({ data, events }: { data: PriceSeries; events: ChartEvent[] }) {
  const usd = (v: number) => formatValue(v, 'per_share')
  const fib = data.fibonacci
  if (!data.levels.length && !fib && !events.length) return null
  return (
    <div className="mt-3 grid gap-4 text-sm lg:grid-cols-3">
      {data.levels.length > 0 && (
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-2">
            Soportes y resistencias
            <GlossaryLink metric="support_resistance" />
          </h3>
          <ul className="mt-1 space-y-0.5">
            {[...data.levels].reverse().map((lv) => (
              <li key={`${lv.kind}-${String(lv.price)}`}>
                <span className={lv.kind === 'soporte' ? 'text-up' : 'text-down'}>
                  {lv.kind === 'soporte' ? '▲ Soporte' : '▼ Resistencia'}
                </span>{' '}
                {usd(lv.price)}{' '}
                <span className="text-xs text-ink-muted">
                  {lv.touches} {lv.touches === 1 ? 'toque' : 'toques'} · último{' '}
                  {formatDate(lv.last_touch)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {fib && (
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-2">
            Fibonacci ({fib.trend === 'alcista' ? 'desde el mínimo' : 'desde el máximo'})
            <GlossaryLink metric="fibonacci" />
          </h3>
          <ul className="mt-1 space-y-0.5">
            {fib.levels.map((lv) => (
              <li key={lv.ratio}>
                {(lv.ratio * 100).toFixed(1)} %: {usd(lv.price)}
              </li>
            ))}
          </ul>
          <p className="mt-1 text-xs text-ink-muted">
            Mínimo {usd(fib.low)} ({formatDate(fib.low_date)}) · máximo {usd(fib.high)} (
            {formatDate(fib.high_date)})
          </p>
        </div>
      )}
      {events.length > 0 && (
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wide text-ink-2">
            Eventos en el rango
          </h3>
          <ul className="mt-1 max-h-48 space-y-0.5 overflow-y-auto">
            {[...events].reverse().map((e, i) => (
              <li key={`${e.date}-${e.type}-${String(i)}`}>
                <span className="inline-block w-10 text-xs text-ink-muted" aria-hidden>
                  {MARKER_LEGEND[e.type]}
                </span>
                <span className="text-ink-2">{formatDate(e.date)}</span> {e.label}
                {e.detail && <span className="text-xs text-ink-muted"> · {e.detail}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

function toggle<T>(list: T[], item: T): T[] {
  return list.includes(item) ? list.filter((x) => x !== item) : [...list, item]
}

export function ChartTab() {
  const ticker = useTicker()
  const colors = useChartColors()
  const [range, setRange] = useState<PriceRange>('1A')
  const [interval, setIntervalKind] = useState<Interval>('D')
  const [chartType, setChartType] = useState<ChartType>('candles')
  const [overlayIds, setOverlayIds] = useState<string[]>(['sma_50', 'sma_200'])
  const [panes, setPanes] = useState<PaneKey[]>(['volume', 'rsi', 'macd'])
  const [levelIds, setLevelIds] = useState<string[]>([])
  const [eventGroups, setEventGroups] = useState<EventGroup[]>(['earnings', 'split'])

  const overlays = useMemo(
    () => OVERLAY_TOGGLES.filter((t) => overlayIds.includes(t.id)).flatMap((t) => t.keys),
    [overlayIds],
  )
  // 1D y 1S van en barras de 15 min: sin intervalo ni eventos (son diarios) ni volumen.
  const intraday = isIntradayRange(range)
  const shownPanes = useMemo(
    () => (intraday ? panes.filter((p) => !INTRADAY_HIDDEN_PANES.has(p)) : panes),
    [intraday, panes],
  )
  const indicators = useMemo(
    () => [
      ...OVERLAY_TOGGLES.filter((t) => overlayIds.includes(t.id)).map((t) => t.request),
      ...shownPanes.map((p) => PANE_REQUEST[p]).filter((r): r is string => r !== null),
      ...levelIds,
    ],
    [overlayIds, shownPanes, levelIds],
  )
  const { data, error, isPending } = usePrices(ticker, range, intraday ? 'D' : interval, indicators)
  const chartEvents = useChartEvents(ticker, range, eventGroups.length > 0 && !intraday)
  const events = useMemo(() => {
    if (intraday) return []
    const types = new Set(
      EVENT_GROUPS.filter((g) => eventGroups.includes(g.id)).flatMap((g) => g.types),
    )
    return (chartEvents.data?.events ?? []).filter((e) => types.has(e.type))
  }, [chartEvents.data, eventGroups, intraday])

  return (
    <div className="space-y-4">
      {data && <Notices items={data.warnings} />}
      <Card
        title="Gráfica de precio"
        actions={
          <div className="flex flex-wrap gap-2">
            <Segmented
              label="Tipo de gráfica"
              value={chartType}
              options={TYPES}
              onChange={setChartType}
            />
            <Segmented
              label="Intervalo"
              value={interval}
              options={INTERVALS.map((o) => ({ ...o, disabled: intraday }))}
              onChange={setIntervalKind}
            />
            <Segmented label="Rango" value={range} options={RANGES} onChange={setRange} />
          </div>
        }
      >
        <div className="mb-3 space-y-2">
          <div className="flex flex-wrap items-center gap-1.5" aria-label="Superpuestos">
            <span className="mr-1 text-xs text-ink-2">Superpuestos:</span>
            {OVERLAY_TOGGLES.map((t) => (
              <Toggle
                key={t.id}
                label={t.label}
                swatch={colors.series[OVERLAYS[t.keys[0]].color]}
                checked={overlayIds.includes(t.id)}
                onChange={() => {
                  setOverlayIds((ids) => toggle(ids, t.id))
                }}
              />
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-1.5" aria-label="Niveles">
            <span className="mr-1 text-xs text-ink-2">Niveles:</span>
            {LEVEL_TOGGLES.map((t) => (
              <Toggle
                key={t.id}
                label={t.label}
                checked={levelIds.includes(t.id)}
                onChange={() => {
                  setLevelIds((ids) => toggle(ids, t.id))
                }}
              />
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-1.5" aria-label="Eventos">
            <span className="mr-1 text-xs text-ink-2">Eventos:</span>
            {intraday ? (
              <span className="text-xs text-ink-muted">solo con barras diarias (1M o más)</span>
            ) : (
              EVENT_GROUPS.map((g) => (
                <Toggle
                  key={g.id}
                  label={g.label}
                  checked={eventGroups.includes(g.id)}
                  onChange={() => {
                    setEventGroups((ids) => toggle(ids, g.id))
                  }}
                />
              ))
            )}
          </div>
          <div className="flex flex-wrap items-center gap-1.5" aria-label="Paneles">
            <span className="mr-1 text-xs text-ink-2">Paneles:</span>
            {(Object.keys(PANES) as PaneKey[])
              .filter((p) => !intraday || !INTRADAY_HIDDEN_PANES.has(p))
              .map((p) => (
                <Toggle
                  key={p}
                  label={PANES[p].label}
                  checked={panes.includes(p)}
                  onChange={() => {
                    setPanes((list) => toggle(list, p))
                  }}
                />
              ))}
            {intraday && (
              <span className="text-xs text-ink-muted">
                Volumen y OBV: solo con barras diarias (1M o más)
              </span>
            )}
          </div>
        </div>
        {error ? (
          <ErrorState error={error} />
        ) : isPending ? (
          <Loading />
        ) : (
          <>
            <PriceChart
              data={data}
              overlays={overlays}
              panes={shownPanes}
              chartType={chartType}
              colors={colors}
              levels={data.levels}
              fibonacci={data.fibonacci}
              events={events}
            />
            <ChartNotes data={data} events={events} />
          </>
        )}
        <p className="mt-2 text-xs text-ink-muted">
          {intraday
            ? 'Los indicadores se calculan sobre las barras de 15 min.'
            : 'Precios ajustados por splits y dividendos.'}{' '}
          Los paneles comparten el eje de tiempo; usa la rueda del ratón o arrastra para hacer zoom.
          Qué mide y cómo se calcula cada indicador:{' '}
          <Link to={glossaryHref(sectionAnchor('tecnico'))} className="text-accent underline">
            glosario de análisis técnico
          </Link>
          .
        </p>
      </Card>

      {data && (
        <Card
          title={
            <>
              Resumen de señales
              <GlossaryLink entry="senales" />
            </>
          }
        >
          <table className="w-full text-sm">
            <caption className="sr-only">Señal actual de cada indicador</caption>
            <thead>
              <tr className="border-b border-line text-left text-xs text-ink-2">
                <th className="py-1.5 font-medium">Indicador</th>
                <th className="py-1.5 font-medium">Valor</th>
                <th className="py-1.5 font-medium">Señal</th>
                <th className="py-1.5 font-medium">Lectura</th>
              </tr>
            </thead>
            <tbody>
              {data.signals.rows.map((row) => (
                <tr key={row.indicator} className="border-b border-line/60 last:border-0">
                  <td className="py-1.5">{row.indicator}</td>
                  <td className="py-1.5">
                    {row.value == null ? '—' : formatValue(row.value, 'ratio')}
                  </td>
                  <td className="py-1.5">
                    <SignalBadge signal={row.signal}>{row.signal}</SignalBadge>
                  </td>
                  <td className="py-1.5 text-ink-2">{row.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2 text-xs text-ink-muted">
            Conteo: {data.signals.counts.alcista} alcistas · {data.signals.counts.bajista} bajistas
            · {data.signals.counts.neutral} neutrales (calculado sobre datos diarios).
          </p>
          <div className="mt-2">
            <Sources sources={data.sources} />
          </div>
        </Card>
      )}
    </div>
  )
}
