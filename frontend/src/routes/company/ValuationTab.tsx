import { useMemo, useState } from 'react'
import { Link } from 'react-router'

import type { DcfInput, DcfOut, Valuation } from '../../api/client'
import {
  useDcf,
  useDeleteScenario,
  useSaveScenario,
  useScenarios,
  useValuation,
} from '../../api/hooks'
import { EChart } from '../../components/charts/EChart'
import { GlossaryLink } from '../../components/glossary'
import { KpiCard } from '../../components/indicators'
import { Card, ErrorState, Loading, Notices, Unavailable } from '../../components/ui'
import { Change, DateText, MetricValue, Sources } from '../../components/values'
import { formatDate, formatValue } from '../../lib/format'
import { useChartColors } from '../../lib/theme-context'
import { useDebounced } from '../../lib/useDebounced'
import { useTicker } from '../useTicker'
import { AssumptionsForm } from './valuation/AssumptionsForm'
import { fcfOption, footballOption, sensitivityOption } from './valuation/charts'

const usd = (v: number | null | undefined) => formatValue(v, 'per_share')

function sameInput(a: DcfInput, b: DcfInput): boolean {
  return JSON.stringify(a) === JSON.stringify(b)
}

export function ValuationTab() {
  const ticker = useTicker()
  const { data, error, isPending } = useValuation(ticker)
  if (isPending) return <Loading label="Calculando la valoración…" />
  if (error) return <ErrorState error={error} />
  if (!data.available || !data.defaults || !data.dcf) return <Unavailable note={data.note} />
  return (
    <ValuationView
      key={ticker}
      ticker={ticker}
      valuation={data}
      defaults={data.defaults}
      initial={data.dcf}
    />
  )
}

function ValuationView({
  ticker,
  valuation,
  defaults,
  initial,
}: {
  ticker: string
  valuation: Valuation
  defaults: DcfInput
  initial: DcfOut
}) {
  const colors = useChartColors()
  const [input, setInput] = useState<DcfInput>(defaults)
  const debounced = useDebounced(input, 300)
  const changed = !sameInput(debounced, defaults)
  const query = useDcf(ticker, changed ? debounced : null)
  // Con los supuestos precargados se usa el DCF que ya trajo la valoración.
  const dcf: DcfOut = (changed ? query.data : null) ?? initial
  const recalculating = changed && (query.isFetching || !sameInput(input, debounced))

  const ranges = useMemo(() => [...dcf.ranges, ...valuation.ranges], [dcf.ranges, valuation.ranges])
  const charts = useMemo(
    () => ({
      fcf: fcfOption(colors, valuation, dcf),
      sensitivity: dcf.sensitivity.values.length ? sensitivityOption(colors, dcf) : null,
      football: ranges.length ? footballOption(colors, ranges, dcf.price) : null,
    }),
    [colors, valuation, dcf, ranges],
  )
  const notices = [
    ...valuation.warnings,
    query.error ? `No se pudo recalcular: ${query.error.message}` : null,
  ]

  return (
    <div className="space-y-4">
      <Notices items={notices} />
      <p className="text-xs text-ink-2">
        Con el TTM al <DateText iso={valuation.period_end} /> y el cierre del{' '}
        <DateText iso={valuation.price_date} />. Son estimaciones que dependen de los supuestos:
        edítalos y el resultado se recalcula al momento.
        {valuation.financial_company &&
          ' Empresa financiera: el DCF no aplica; se muestran el DDM, los múltiplos y Graham.'}
      </p>

      <dl
        className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6"
        aria-busy={recalculating}
      >
        <KpiCard
          label="Valor intrínseco (DCF)"
          metric={dcf.per_share}
          format="per_share"
          glossary="dcf_per_share"
        />
        <KpiCard label="Precio" metric={{ value: dcf.price }} format="per_share" />
        <div className="rounded-md border border-line bg-surface px-3 py-2">
          <dt className="text-xs text-ink-2">
            Upside / downside
            <GlossaryLink metric="upside" />
          </dt>
          <dd className="mt-0.5 text-lg font-semibold">
            {dcf.upside == null ? (
              <MetricValue value={null} naReason={dcf.per_share.na_reason} format="percent" />
            ) : (
              <Change value={dcf.upside} />
            )}
          </dd>
        </div>
        <KpiCard
          label="Margen de seguridad"
          metric={{ value: dcf.margin_of_safety, na_reason: dcf.per_share.na_reason }}
          format="percent"
          glossary="margin_of_safety"
        />
        <KpiCard
          label="Crecimiento implícito"
          metric={dcf.implied_growth}
          format="percent"
          glossary="implied_growth"
          hint="DCF inverso, etapa 1"
        />
        <KpiCard
          label="Peso del valor terminal"
          metric={{ value: dcf.terminal_share, na_reason: dcf.per_share.na_reason }}
          format="percent"
          glossary="terminal_share"
        />
      </dl>
      {recalculating && (
        <p role="status" className="text-xs text-ink-muted">
          Recalculando…
        </p>
      )}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <Card title="Supuestos">
          <AssumptionsForm
            valuation={valuation}
            value={input}
            dcf={dcf}
            onChange={setInput}
            onReset={() => {
              setInput(defaults)
            }}
          />
        </Card>
        <div className="min-w-0 space-y-4">
          {charts.football && (
            <Card
              title={
                <>
                  Football field: valor por método
                  <GlossaryLink metric="football_field" />
                </>
              }
            >
              <EChart
                option={charts.football}
                height={Math.max(180, 40 * ranges.length + 40)}
                label="Rango de valor por acción de cada método contra el precio actual"
              />
            </Card>
          )}
          {(dcf.projection.length > 0 || valuation.fcf_history.some((h) => h.value != null)) && (
            <Card title="Flujo libre histórico y proyectado">
              <EChart option={charts.fcf} height={220} label="FCF por año fiscal y proyección" />
            </Card>
          )}
        </div>
      </div>

      {dcf.projection.length > 0 && <ProjectionTable dcf={dcf} valuation={valuation} />}

      {charts.sensitivity && (
        <Card
          title={
            <>
              Sensibilidad del valor por acción: WACC × g
              <GlossaryLink metric="sensitivity" />
            </>
          }
        >
          <p className="mb-2 text-xs text-ink-2">
            Azul: arriba del precio actual ({usd(dcf.price)}); rojo: abajo. El recuadro marca los
            supuestos actuales.
          </p>
          <EChart
            option={charts.sensitivity}
            height={260}
            label="Mapa de sensibilidad del valor por acción según WACC y crecimiento terminal"
          />
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        <MultiplesCard valuation={valuation} />
        <OtherMethods valuation={valuation} dcf={dcf} />
      </div>

      <ComparablesCard ticker={ticker} valuation={valuation} />

      <Scenarios ticker={ticker} input={input} onLoad={setInput} />
      <Sources sources={valuation.sources} />
    </div>
  )
}

function ProjectionTable({ dcf, valuation }: { dcf: DcfOut; valuation: Valuation }) {
  const money = (v: number | null | undefined) => formatValue(v, 'currency')
  const lastYear = valuation.fcf_history.at(-1)?.fiscal_year
  return (
    <Card title="Flujos proyectados">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="sr-only">Flujos proyectados del DCF</caption>
          <thead>
            <tr className="border-b border-line text-xs text-ink-2">
              <th scope="col" className="py-1.5 text-left font-medium">
                Año
              </th>
              {dcf.projection.map((p) => (
                <th key={p.year} scope="col" className="px-2 py-1.5 text-right font-medium">
                  {lastYear ? `FY${String(lastYear + p.year)}e` : `+${String(p.year)}`}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(
              [
                ['Crecimiento', (p) => formatValue(p.growth, 'percent')],
                ['FCF', (p) => money(p.fcf)],
                ['Factor de descuento', (p) => formatValue(p.discount_factor, 'ratio')],
                ['Valor presente', (p) => money(p.present_value)],
              ] as [string, (p: DcfOut['projection'][number]) => string][]
            ).map(([label, fmt]) => (
              <tr key={label} className="border-b border-line/60 last:border-0">
                <th scope="row" className="py-1.5 pr-3 text-left font-normal whitespace-nowrap">
                  {label}
                </th>
                {dcf.projection.map((p) => (
                  <td key={p.year} className="px-2 py-1.5 text-right whitespace-nowrap">
                    {fmt(p)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <dl className="mt-3 grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2 lg:grid-cols-3">
        {(
          [
            ['Valor terminal', money(dcf.terminal_value)],
            ['VP del valor terminal', money(dcf.pv_terminal)],
            ['Enterprise value', money(dcf.enterprise_value)],
            ['− Deuda neta', money(valuation.net_debt)],
            ['= Valor del capital', money(dcf.equity_value)],
            ['÷ Acciones diluidas', formatValue(valuation.shares, 'shares')],
          ] as const
        ).map(([label, text]) => (
          <div key={label} className="flex justify-between gap-3 border-b border-line/40 py-1">
            <dt className="text-ink-2">{label}</dt>
            <dd className="font-medium text-ink">{text}</dd>
          </div>
        ))}
      </dl>
    </Card>
  )
}

function MultiplesCard({ valuation }: { valuation: Valuation }) {
  const x = (v: number | null | undefined) => formatValue(v, 'multiple')
  return (
    <Card
      className="min-w-0 lg:col-span-2"
      title={
        <>
          Múltiplos históricos
          <GlossaryLink metric="multiples" />
        </>
      }
    >
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="sr-only">Múltiplos actuales contra su historia</caption>
          <thead>
            <tr className="border-b border-line text-right text-xs text-ink-2">
              <th scope="col" className="py-1.5 text-left font-medium">
                Múltiplo
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Actual
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Media 5A
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Mediana 5A
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Media 10A
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Mediana 10A
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Precio a la mediana
              </th>
            </tr>
          </thead>
          <tbody>
            {valuation.multiples.map((m) => (
              <tr key={m.key} className="border-b border-line/60 text-right last:border-0">
                <th scope="row" className="py-1.5 text-left font-normal">
                  {m.label}
                </th>
                <td className="px-2 py-1.5 font-medium">{x(m.current)}</td>
                <td className="px-2 py-1.5">{x(m.mean_5y)}</td>
                <td className="px-2 py-1.5">{x(m.median_5y)}</td>
                <td className="px-2 py-1.5">{x(m.mean_10y)}</td>
                <td className="px-2 py-1.5">{x(m.median_10y)}</td>
                <td className="px-2 py-1.5 font-medium">{usd(m.implied_price)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-xs text-ink-muted">
        Historia trimestral; "—" con menos de 4 trimestres válidos o con la métrica TTM ≤ 0.
      </p>
    </Card>
  )
}

function ComparablesCard({ ticker, valuation }: { ticker: string; valuation: Valuation }) {
  const x = (v: number | null | undefined) => formatValue(v, 'multiple')
  const usable = valuation.comparables.some((c) => c.median != null)
  return (
    <Card
      className="min-w-0"
      title={
        <>
          Comparables: múltiplos de sus pares
          <GlossaryLink metric="comparables" />
        </>
      }
      actions={
        <Link
          to={`/empresa/${encodeURIComponent(ticker)}/pares`}
          className="text-xs text-accent underline"
        >
          Ver pares
        </Link>
      }
    >
      {valuation.comparables_note && (
        <p className="mb-2 text-sm text-ink-2">{valuation.comparables_note}</p>
      )}
      {usable && (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">
              Precio implícito con los múltiplos actuales de los pares
            </caption>
            <thead>
              <tr className="border-b border-line text-right text-xs text-ink-2">
                <th scope="col" className="py-1.5 text-left font-medium">
                  Múltiplo
                </th>
                <th scope="col" className="px-2 py-1.5 font-medium">
                  {ticker}
                </th>
                <th scope="col" className="px-2 py-1.5 font-medium">
                  Mediana de pares
                </th>
                <th scope="col" className="px-2 py-1.5 font-medium">
                  Cuartiles 25–75
                </th>
                <th scope="col" className="px-2 py-1.5 font-medium">
                  Pares con dato
                </th>
                <th scope="col" className="px-2 py-1.5 font-medium">
                  Precio a la mediana
                </th>
                <th scope="col" className="px-2 py-1.5 font-medium">
                  Rango
                </th>
              </tr>
            </thead>
            <tbody>
              {valuation.comparables.map((c) => (
                <tr key={c.key} className="border-b border-line/60 text-right last:border-0">
                  <th scope="row" className="py-1.5 text-left font-normal">
                    {c.label}
                  </th>
                  <td className="px-2 py-1.5 font-medium">{x(c.current)}</td>
                  <td className="px-2 py-1.5">{x(c.median)}</td>
                  <td className="px-2 py-1.5">
                    {c.p25 != null && c.p75 != null ? `${x(c.p25)} – ${x(c.p75)}` : '—'}
                  </td>
                  <td className="px-2 py-1.5">{c.peers}</td>
                  <td className="px-2 py-1.5 font-medium">{usd(c.implied_price)}</td>
                  <td className="px-2 py-1.5">
                    {c.implied_low != null && c.implied_high != null
                      ? `${usd(c.implied_low)} – ${usd(c.implied_high)}`
                      : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-2 text-xs text-ink-muted">
        Múltiplos actuales de los pares con datos cargados
        {valuation.comparables_peers.length > 0 && ` (${valuation.comparables_peers.join(', ')})`}.
        Solo cuentan los positivos y hacen falta 3 por múltiplo. El rango de cuartiles entra al
        football field.
      </p>
    </Card>
  )
}

function OtherMethods({ valuation, dcf }: { valuation: Valuation; dcf: DcfOut }) {
  const g = valuation.graham
  return (
    <Card className="min-w-0" title="Graham y dividendos">
      <dl className="space-y-3 text-sm">
        <div>
          <dt className="text-xs text-ink-2">
            Número de Graham
            <GlossaryLink metric="graham_number" />
          </dt>
          <dd className="text-lg font-semibold">
            <MetricValue value={g?.value.value} naReason={g?.value.na_reason} format="per_share" />
          </dd>
          <dd className="text-xs text-ink-muted">
            EPS TTM {usd(g?.eps)} · valor en libros por acción {usd(g?.bvps)}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-ink-2">
            DDM (Gordon)
            <GlossaryLink metric="ddm" />
          </dt>
          <dd className="text-lg font-semibold">
            <MetricValue value={dcf.ddm.value} naReason={dcf.ddm.na_reason} format="per_share" />
          </dd>
          <dd className="text-xs text-ink-muted">
            Ke {formatValue(dcf.cost_of_equity, 'percent')}; el crecimiento del dividendo se edita
            en los supuestos.
          </dd>
        </div>
      </dl>
    </Card>
  )
}

function Scenarios({
  ticker,
  input,
  onLoad,
}: {
  ticker: string
  input: DcfInput
  onLoad: (input: DcfInput) => void
}) {
  const list = useScenarios(ticker)
  const save = useSaveScenario(ticker)
  const remove = useDeleteScenario(ticker)
  const [name, setName] = useState('')
  const error = save.error ?? remove.error

  return (
    <Card
      title={
        <>
          Escenarios
          <GlossaryLink metric="scenarios" />
        </>
      }
    >
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (!name.trim()) return
          save.mutate(
            { name, assumptions: input },
            {
              onSuccess: () => {
                setName('')
              },
            },
          )
        }}
      >
        <label htmlFor="scenario-name" className="text-xs text-ink-2">
          Guardar los supuestos actuales como
        </label>
        <input
          id="scenario-name"
          value={name}
          maxLength={64}
          placeholder="ej. conservador"
          onChange={(e) => {
            setName(e.target.value)
          }}
          className="w-44 rounded-md border border-line bg-surface px-2 py-1 text-sm text-ink"
        />
        <button
          type="submit"
          disabled={!name.trim() || save.isPending}
          className="rounded-md border border-line px-2.5 py-1 text-xs hover:bg-surface-2 disabled:opacity-40"
        >
          Guardar escenario
        </button>
        {error && (
          <span role="alert" className="text-xs text-down">
            {error.message}
          </span>
        )}
      </form>
      {list.data && list.data.length > 0 ? (
        <table className="mt-3 w-full text-sm">
          <caption className="sr-only">Escenarios guardados</caption>
          <thead>
            <tr className="border-b border-line text-xs text-ink-2">
              <th scope="col" className="py-1.5 text-left font-medium">
                Escenario
              </th>
              <th scope="col" className="py-1.5 text-left font-medium">
                Guardado
              </th>
              <th scope="col" className="py-1.5 text-right font-medium">
                Valor por acción
              </th>
              <th scope="col" className="py-1.5 text-right font-medium">
                Upside entonces
              </th>
              <th scope="col" className="py-1.5">
                <span className="sr-only">Acciones</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {list.data.map((s) => (
              <tr key={s.id} className="border-b border-line/60 last:border-0">
                <th scope="row" className="py-1.5 text-left font-normal">
                  {s.name}
                </th>
                <td className="py-1.5 text-ink-2">{formatDate(s.created_at)}</td>
                <td className="py-1.5 text-right">{usd(s.per_share)}</td>
                <td className="py-1.5 text-right">
                  {s.upside == null ? '—' : <Change value={s.upside} />}
                </td>
                <td className="py-1.5 text-right text-xs whitespace-nowrap">
                  <button
                    type="button"
                    className="text-accent hover:underline"
                    onClick={() => {
                      onLoad(s.assumptions)
                    }}
                  >
                    Cargar
                  </button>{' '}
                  <button
                    type="button"
                    className="ml-2 text-down hover:underline"
                    aria-label={`Borrar el escenario ${s.name}`}
                    onClick={() => {
                      if (window.confirm(`¿Borrar el escenario «${s.name}»?`)) remove.mutate(s.id)
                    }}
                  >
                    Borrar
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="mt-2 text-xs text-ink-muted">Todavía no hay escenarios guardados.</p>
      )}
    </Card>
  )
}
