import { useMemo, useState } from 'react'
import { Link } from 'react-router'

import type { Interval, PriceRange } from '../../api/client'
import { usePrices } from '../../api/hooks'
import { PriceChart } from '../../components/charts/PriceChart'
import {
  OVERLAYS,
  PANES,
  RANGES,
  type ChartType,
  type PaneKey,
} from '../../components/charts/priceChartConfig'
import { GlossaryLink } from '../../components/glossary'
import { SignalBadge } from '../../components/indicators'
import { Card, ErrorState, Loading, Notices, Segmented, Toggle } from '../../components/ui'
import { Sources } from '../../components/values'
import { formatValue } from '../../lib/format'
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

  const overlays = useMemo(
    () => OVERLAY_TOGGLES.filter((t) => overlayIds.includes(t.id)).flatMap((t) => t.keys),
    [overlayIds],
  )
  const indicators = useMemo(
    () => [
      ...OVERLAY_TOGGLES.filter((t) => overlayIds.includes(t.id)).map((t) => t.request),
      ...panes.map((p) => PANE_REQUEST[p]).filter((r): r is string => r !== null),
    ],
    [overlayIds, panes],
  )
  const { data, error, isPending } = usePrices(ticker, range, interval, indicators)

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
              options={INTERVALS}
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
          <div className="flex flex-wrap items-center gap-1.5" aria-label="Paneles">
            <span className="mr-1 text-xs text-ink-2">Paneles:</span>
            {(Object.keys(PANES) as PaneKey[]).map((p) => (
              <Toggle
                key={p}
                label={PANES[p].label}
                checked={panes.includes(p)}
                onChange={() => {
                  setPanes((list) => toggle(list, p))
                }}
              />
            ))}
          </div>
        </div>
        {error ? (
          <ErrorState error={error} />
        ) : isPending ? (
          <Loading />
        ) : (
          <PriceChart
            data={data}
            overlays={overlays}
            panes={panes}
            chartType={chartType}
            colors={colors}
          />
        )}
        <p className="mt-2 text-xs text-ink-muted">
          Precios ajustados por splits y dividendos. Los paneles comparten el eje de tiempo; usa la
          rueda del ratón o arrastra para hacer zoom. Qué mide y cómo se calcula cada indicador:{' '}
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
