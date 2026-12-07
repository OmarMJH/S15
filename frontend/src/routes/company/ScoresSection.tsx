import { useMemo } from 'react'

import type { Altman, Beneish, Piotroski } from '../../api/client'
import { useScores } from '../../api/hooks'
import { EChart } from '../../components/charts/EChart'
import { axisStyle, baseOption, type ChartOption } from '../../components/charts/options'
import { GlossaryLink } from '../../components/glossary'
import { Card, ErrorState, Loading } from '../../components/ui'
import { DateText, MetricValue } from '../../components/values'
import { cx } from '../../lib/cx'
import { formatValue } from '../../lib/format'
import { useChartColors, type ChartColors } from '../../lib/theme-context'

const GROUPS = [
  ['rentabilidad', 'Rentabilidad'],
  ['apalancamiento', 'Apalancamiento y liquidez'],
  ['eficiencia', 'Eficiencia'],
] as const

const ZONES = {
  segura: { label: 'Zona segura', icon: '●', cls: 'border-up/40 text-up', bar: 'bg-up/25' },
  gris: { label: 'Zona gris', icon: '◐', cls: 'border-warn/50 text-warn', bar: 'bg-warn/25' },
  peligro: {
    label: 'Zona de peligro',
    icon: '▲',
    cls: 'border-down/40 text-down',
    bar: 'bg-down/25',
  },
} as const

function reading(score: number): string {
  if (score >= 8) return 'Fuerte'
  if (score <= 2) return 'Débil'
  return 'Intermedio'
}

function piotroskiHistory(colors: ChartColors, f: Piotroski): ChartOption {
  return {
    ...baseOption(colors),
    legend: { show: false },
    grid: { left: 8, right: 8, top: 16, bottom: 8, containLabel: true },
    tooltip: {
      ...(baseOption(colors).tooltip as object),
      trigger: 'axis',
      valueFormatter: (v: number | null) => (v == null ? 'N/A' : `${String(v)} de 9`),
    },
    xAxis: {
      type: 'category',
      data: f.history.map((h) => `FY${String(h.fiscal_year)}`),
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    yAxis: { type: 'value', min: 0, max: 9, interval: 3, ...axisStyle(colors) },
    series: [
      {
        name: 'F-Score',
        type: 'bar',
        data: f.history.map((h) => h.value),
        barMaxWidth: 28,
        itemStyle: { color: colors.series[0], borderRadius: [4, 4, 0, 0] },
      },
    ],
  }
}

function altmanHistory(colors: ChartColors, z: Altman): ChartOption {
  const fmt = (v: number) => formatValue(v, 'ratio')
  return {
    ...baseOption(colors),
    legend: { show: false },
    grid: { left: 8, right: 16, top: 16, bottom: 8, containLabel: true },
    tooltip: { ...(baseOption(colors).tooltip as object), trigger: 'axis', valueFormatter: fmt },
    xAxis: {
      type: 'category',
      data: z.history.map((h) => `FY${String(h.fiscal_year)}`),
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    yAxis: { type: 'value', scale: true, ...axisStyle(colors) },
    series: [
      {
        name: z.model === 'Z' ? 'Z' : 'Z″',
        type: 'line',
        data: z.history.map((h) => h.value),
        showSymbol: true,
        symbolSize: 8,
        lineStyle: { width: 2, color: colors.series[0] },
        itemStyle: { color: colors.series[0] },
        markLine: {
          silent: true,
          symbol: 'none',
          lineStyle: { type: 'dashed', width: 1, color: colors.muted },
          label: { color: colors.ink2, position: 'insideEndTop' },
          data: [
            { yAxis: z.safe_above, label: { formatter: `segura > ${fmt(z.safe_above)}` } },
            {
              yAxis: z.distress_below,
              label: { formatter: `peligro < ${fmt(z.distress_below)}` },
            },
          ],
        },
      },
    ],
  }
}

function PiotroskiCard({ f, colors }: { f: Piotroski; colors: ChartColors }) {
  const option = useMemo(() => piotroskiHistory(colors, f), [colors, f])
  return (
    <Card
      title={
        <>
          Piotroski F-Score · FY{f.fiscal_year}
          <GlossaryLink metric="piotroski" />
        </>
      }
    >
      <div className="flex flex-wrap items-baseline gap-3">
        {f.score == null ? (
          <MetricValue value={null} naReason={f.na_reason} format="count" className="text-2xl" />
        ) : (
          <>
            <p className="text-3xl font-semibold text-ink">
              {f.score}
              <span className="text-base font-normal text-ink-2">
                {' '}
                de {f.evaluated}
                {f.evaluated < 9 && ' evaluables'}
              </span>
            </p>
            <span className="rounded-full border border-line px-2 py-0.5 text-xs text-ink-2">
              {reading(f.score)}
            </span>
          </>
        )}
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        {GROUPS.map(([group, label]) => (
          <div key={group}>
            <p className="text-xs font-medium text-ink-2">{label}</p>
            <ul className="mt-1 space-y-1.5 text-sm">
              {f.criteria
                .filter((c) => c.group === group)
                .map((c) => (
                  <li key={c.key} className="flex gap-1.5">
                    <span
                      aria-hidden
                      className={cx(
                        'w-4 shrink-0 text-center',
                        c.passed === true && 'text-up',
                        c.passed === false && 'text-down',
                        c.passed == null && 'text-ink-muted',
                      )}
                    >
                      {c.passed === true ? '✓' : c.passed === false ? '✗' : '–'}
                    </span>
                    <span>
                      <span className="sr-only">
                        {c.passed === true
                          ? 'Cumple: '
                          : c.passed === false
                            ? 'No cumple: '
                            : 'Sin datos: '}
                      </span>
                      {c.label}
                      <span className="block text-xs text-ink-muted">
                        {formatValue(c.current, c.format)}
                        {c.previous != null &&
                          ` · año anterior ${formatValue(c.previous, c.format)}`}
                      </span>
                    </span>
                  </li>
                ))}
            </ul>
          </div>
        ))}
      </div>
      {f.history.length > 1 && (
        <div className="mt-3">
          <p className="text-xs text-ink-2">Por año fiscal</p>
          <EChart option={option} height={150} label="F-Score por año fiscal" />
        </div>
      )}
    </Card>
  )
}

/** Barra de zonas con el valor marcado; la escala llega al doble del límite seguro. */
function ZoneBar({ z }: { z: Altman }) {
  if (z.value == null) return null
  const max = z.safe_above * 2
  const pos = (v: number) => `${String(Math.min(100, Math.max(0, (v / max) * 100)))}%`
  return (
    <div className="mt-3">
      <div
        className="relative h-2 overflow-hidden rounded-full"
        role="meter"
        aria-label="Zona de la Z de Altman"
        aria-valuemin={0}
        aria-valuemax={max}
        aria-valuenow={Math.min(max, Math.max(0, z.value))}
      >
        <div
          className={cx('absolute inset-y-0 left-0', ZONES.peligro.bar)}
          style={{ width: pos(z.distress_below) }}
        />
        <div
          className={cx('absolute inset-y-0', ZONES.gris.bar)}
          style={{ left: pos(z.distress_below), width: pos(z.safe_above - z.distress_below) }}
        />
        <div
          className={cx('absolute inset-y-0 right-0', ZONES.segura.bar)}
          style={{ left: pos(z.safe_above) }}
        />
      </div>
      <div className="relative h-0">
        <span
          aria-hidden
          className="absolute -top-3.5 h-3.5 w-3.5 -translate-x-1/2 rounded-full border-2 border-surface bg-ink"
          style={{ left: pos(z.value) }}
        />
      </div>
      <div className="mt-1 flex justify-between text-xs text-ink-muted">
        <span>Peligro &lt; {formatValue(z.distress_below, 'ratio')}</span>
        <span>Gris</span>
        <span>Segura &gt; {formatValue(z.safe_above, 'ratio')}</span>
      </div>
    </div>
  )
}

function AltmanCard({ z, colors }: { z: Altman; colors: ChartColors }) {
  const option = useMemo(() => altmanHistory(colors, z), [colors, z])
  const zone = z.zone ? ZONES[z.zone] : null
  return (
    <Card
      title={
        <>
          Altman Z-Score
          <GlossaryLink metric="altman_z" />
        </>
      }
    >
      <p className="text-xs text-ink-2">{z.label}</p>
      <div className="mt-1 flex flex-wrap items-baseline gap-3">
        <MetricValue
          value={z.value}
          naReason={z.na_reason}
          format="ratio"
          className="text-3xl font-semibold text-ink"
        />
        {zone && (
          <span className={cx('rounded-full border px-2 py-0.5 text-xs', zone.cls)}>
            <span aria-hidden>{zone.icon}</span> {zone.label}
          </span>
        )}
      </div>
      <ZoneBar z={z} />
      {z.components.length > 0 && (
        <table className="mt-4 w-full text-sm">
          <caption className="sr-only">Componentes de la Z de Altman</caption>
          <thead>
            <tr className="border-b border-line text-left text-xs text-ink-2">
              <th scope="col" className="py-1 font-medium">
                Componente
              </th>
              <th scope="col" className="py-1 pl-2 text-right font-medium whitespace-nowrap">
                Valor
              </th>
              <th scope="col" className="py-1 pl-2 text-right font-medium whitespace-nowrap">
                × Peso
              </th>
              <th scope="col" className="py-1 pl-2 text-right font-medium whitespace-nowrap">
                Aporta
              </th>
            </tr>
          </thead>
          <tbody>
            {z.components.map((c) => (
              <tr key={c.key} className="border-b border-line/60 last:border-0">
                <th scope="row" className="py-1 text-left font-normal">
                  <span className="text-ink-muted">{c.key.toUpperCase()}</span> {c.label}
                </th>
                <td className="py-1 pl-2 text-right">
                  <MetricValue value={c.value} naReason="faltan datos" format="ratio" />
                </td>
                <td className="py-1 pl-2 text-right text-ink-2">
                  {formatValue(c.weight, 'ratio')}
                </td>
                <td className="py-1 pl-2 text-right">
                  {formatValue(c.value == null ? null : c.value * c.weight, 'ratio')}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="mt-2 text-xs text-ink-muted">
        Actual con el TTM al <DateText iso={z.period_end} /> y el cierre del{' '}
        <DateText iso={z.price_date} />. La historia usa el precio al cierre de cada año fiscal.
      </p>
      {z.history.some((h) => h.value != null) && (
        <div className="mt-3">
          <p className="text-xs text-ink-2">Por año fiscal</p>
          <EChart option={option} height={170} label="Z de Altman por año fiscal" />
        </div>
      )}
    </Card>
  )
}

function beneishHistory(colors: ChartColors, m: Beneish): ChartOption {
  const fmt = (v: number) => formatValue(v, 'ratio')
  return {
    ...baseOption(colors),
    legend: { show: false },
    grid: { left: 8, right: 16, top: 16, bottom: 8, containLabel: true },
    tooltip: { ...(baseOption(colors).tooltip as object), trigger: 'axis', valueFormatter: fmt },
    xAxis: {
      type: 'category',
      data: m.history.map((h) => `FY${String(h.fiscal_year)}`),
      ...axisStyle(colors),
      splitLine: { show: false },
    },
    yAxis: { type: 'value', scale: true, ...axisStyle(colors) },
    series: [
      {
        name: 'M-Score',
        type: 'line',
        data: m.history.map((h) => h.value),
        showSymbol: true,
        symbolSize: 8,
        lineStyle: { width: 2, color: colors.series[0] },
        itemStyle: { color: colors.series[0] },
        markLine: {
          silent: true,
          symbol: 'none',
          lineStyle: { type: 'dashed', width: 1, color: colors.muted },
          label: { color: colors.ink2, position: 'insideEndTop' },
          data: [{ yAxis: m.threshold, label: { formatter: `umbral ${fmt(m.threshold)}` } }],
        },
      },
    ],
  }
}

function BeneishCard({ m, colors }: { m: Beneish; colors: ChartColors }) {
  const option = useMemo(() => beneishHistory(colors, m), [colors, m])
  const threshold = formatValue(m.threshold, 'ratio')
  return (
    <Card
      title={
        <>
          Beneish M-Score · FY{m.fiscal_year}
          <GlossaryLink metric="beneish_m" />
        </>
      }
      className="lg:col-span-2"
    >
      <div className="flex flex-wrap items-baseline gap-3">
        <MetricValue
          value={m.value}
          naReason={m.na_reason}
          format="ratio"
          className="text-3xl font-semibold text-ink"
        />
        {m.flagged === true && (
          <span className="rounded-full border border-warn/50 px-2 py-0.5 text-xs text-warn">
            <span aria-hidden>▲</span> Posible manipulación (M &gt; {threshold})
          </span>
        )}
        {m.flagged === false && (
          <span className="rounded-full border border-up/40 px-2 py-0.5 text-xs text-up">
            <span aria-hidden>●</span> Sin señal (M ≤ {threshold})
          </span>
        )}
      </div>
      <p className="mt-1 text-xs text-ink-2">
        Arriba de {threshold} el modelo marca posible manipulación de utilidades. Es una alerta para
        revisar los estados, no una prueba: el crecimiento rápido de las ventas también la dispara.
      </p>
      <div className="mt-3 grid gap-x-8 gap-y-3 lg:grid-cols-2">
        <div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="sr-only">Índices del M-Score de Beneish</caption>
              <thead>
                <tr className="border-b border-line text-left text-xs text-ink-2">
                  <th scope="col" className="py-1 font-medium">
                    Índice
                  </th>
                  <th scope="col" className="py-1 pl-2 text-right font-medium">
                    Valor
                  </th>
                  <th scope="col" className="py-1 pl-2 text-right font-medium">
                    <span title="Promedio de las empresas no manipuladoras en Beneish (1999)">
                      Típico
                    </span>
                  </th>
                  <th scope="col" className="py-1 pl-2 text-right font-medium">
                    <span title="Promedio de las empresas manipuladoras en Beneish (1999)">
                      <span className="hidden sm:inline">Manipuladoras</span>
                      <span className="sm:hidden" aria-hidden>
                        Manip.
                      </span>
                      <span className="sr-only sm:hidden">Manipuladoras</span>
                    </span>
                  </th>
                  <th scope="col" className="hidden py-1 pl-2 text-right font-medium sm:table-cell">
                    Aporta
                  </th>
                </tr>
              </thead>
              <tbody>
                {m.indices.map((i) => {
                  // Con peso positivo, pasar el promedio de las manipuladoras empuja hacia la señal.
                  const high =
                    i.value != null && !i.neutral && i.weight > 0 && i.value >= i.manipulators
                  return (
                    <tr key={i.key} className="border-b border-line/60 last:border-0">
                      <th scope="row" className="py-1 pr-2 text-left font-normal">
                        {i.label}
                        {i.neutral && (
                          <span className="block text-xs text-ink-muted">
                            Sin datos ({i.note ?? 'faltan datos'}): se usa 1
                          </span>
                        )}
                      </th>
                      <td
                        className={cx(
                          'py-1 pl-2 text-right whitespace-nowrap',
                          high && 'font-medium text-warn',
                        )}
                      >
                        {high && (
                          <>
                            <span aria-hidden>▲ </span>
                            <span className="sr-only">
                              Arriba del promedio de las manipuladoras:{' '}
                            </span>
                          </>
                        )}
                        <MetricValue
                          value={i.neutral ? null : i.value}
                          naReason={i.note ?? 'faltan datos'}
                          format="ratio"
                        />
                      </td>
                      <td className="py-1 pl-2 text-right text-ink-2">
                        {formatValue(i.typical, 'ratio')}
                      </td>
                      <td className="py-1 pl-2 text-right text-ink-2">
                        {formatValue(i.manipulators, 'ratio')}
                      </td>
                      <td className="hidden py-1 pl-2 text-right sm:table-cell">
                        {formatValue(i.contribution, 'ratio')}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-ink-muted">
            Último año fiscal contra el anterior. Típico y Manipuladoras son los promedios del
            estudio original (Beneish, 1999).
          </p>
        </div>
        {m.history.some((h) => h.value != null) && (
          <div>
            <p className="text-xs text-ink-2">Por año fiscal</p>
            <EChart option={option} height={240} label="M-Score de Beneish por año fiscal" />
          </div>
        )}
      </div>
    </Card>
  )
}

/** Scores de calidad (módulo F) arriba de los ratios. */
export function ScoresSection({ ticker }: { ticker: string }) {
  const colors = useChartColors()
  const { data, error, isPending } = useScores(ticker)
  if (isPending) return <Loading label="Calculando scores…" />
  if (error) return <ErrorState error={error} />
  if (!data.available) return null
  return (
    <section aria-labelledby="scores-titulo" className="space-y-2">
      <h2 id="scores-titulo" className="text-sm font-semibold text-ink">
        Scores de calidad
      </h2>
      <div className="grid gap-4 lg:grid-cols-2">
        {data.piotroski ? (
          <PiotroskiCard f={data.piotroski} colors={colors} />
        ) : (
          <Card title="Piotroski F-Score">
            <p className="text-sm text-ink-2">Sin años fiscales suficientes.</p>
          </Card>
        )}
        {data.altman && <AltmanCard z={data.altman} colors={colors} />}
        {data.beneish && <BeneishCard m={data.beneish} colors={colors} />}
      </div>
    </section>
  )
}
