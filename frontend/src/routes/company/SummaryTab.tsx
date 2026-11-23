import { useState } from 'react'

import type { PriceRange } from '../../api/client'
import { usePrices, useSummary } from '../../api/hooks'
import { PriceChart } from '../../components/charts/PriceChart'
import { RANGES, type PaneKey } from '../../components/charts/priceChartConfig'
import { KpiCard, RangeBar, SignalBadges } from '../../components/indicators'
import { Card, ErrorState, Loading, Notices, Segmented } from '../../components/ui'
import { Sources } from '../../components/values'
import { useChartColors } from '../../lib/theme-context'
import { useTicker } from '../useTicker'

const NO_INDICATORS: string[] = []
const NO_OVERLAYS: string[] = []
const NO_PANES: PaneKey[] = []
const MONTHS = ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic']

function fiscalYearEnd(mmdd: string | null | undefined): string | null {
  if (mmdd?.length !== 4) return null
  const month = Number(mmdd.slice(0, 2))
  return `${String(Number(mmdd.slice(2)))} ${MONTHS[month - 1] ?? ''}`
}

export function SummaryTab() {
  const ticker = useTicker()
  const [range, setRange] = useState<PriceRange>('1A')
  const summary = useSummary(ticker)
  const prices = usePrices(ticker, range, 'D', NO_INDICATORS)
  const colors = useChartColors()

  if (summary.isPending)
    return <Loading label={`Cargando ${ticker}… la primera consulta descarga el historial`} />
  if (summary.error) return <ErrorState error={summary.error} />
  const s = summary.data
  const k = s.kpis

  return (
    <div className="space-y-4">
      <Notices items={[...s.warnings, s.fundamentals_available ? null : s.fundamentals_note]} />
      <div className="grid gap-4 lg:grid-cols-3">
        <Card
          className="lg:col-span-2"
          title="Precio"
          actions={<Segmented label="Rango" value={range} options={RANGES} onChange={setRange} />}
        >
          {prices.error ? (
            <ErrorState error={prices.error} />
          ) : prices.data ? (
            <PriceChart
              data={prices.data}
              overlays={NO_OVERLAYS}
              panes={NO_PANES}
              chartType="area"
              colors={colors}
            />
          ) : (
            <Loading />
          )}
        </Card>
        <Card title="Indicadores clave">
          <dl className="grid grid-cols-2 gap-2">
            <KpiCard label="Market cap" metric={k.market_cap} format="currency" />
            <KpiCard label="Enterprise Value" metric={k.enterprise_value} format="currency" />
            <KpiCard label="P/E (TTM)" metric={k.pe} format="multiple" />
            <KpiCard label="EV/EBITDA" metric={k.ev_ebitda} format="multiple" />
            <KpiCard label="Dividend yield" metric={k.dividend_yield} format="percent" />
            <KpiCard label="Beta (5A, semanal)" metric={k.beta} format="ratio" />
            <KpiCard label="Volumen prom. 3M" metric={k.avg_volume_3m} format="shares" />
          </dl>
          {s.range_52w && s.price && (
            <div className="mt-4">
              <RangeBar
                label="Rango 52 semanas"
                low={s.range_52w.low}
                high={s.range_52w.high}
                value={s.price.last}
              />
            </div>
          )}
        </Card>
      </div>
      <Card title="Señales">
        {s.signals.rows.length > 0 ? (
          <>
            <SignalBadges summary={s.signals} />
            <p className="mt-2 text-xs text-ink-muted">
              {s.signals.counts.alcista} alcistas · {s.signals.counts.bajista} bajistas ·{' '}
              {s.signals.counts.neutral} neutrales. Detalle en la pestaña Gráfica.
            </p>
          </>
        ) : (
          <p className="text-sm text-ink-2">Sin historia suficiente para calcular señales.</p>
        )}
      </Card>
      <Card title="Empresa">
        <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <Item
            label="Industria (SIC)"
            value={s.sic_description ? `${s.sic_description} (${s.sic ?? ''})` : null}
          />
          <Item label="CIK" value={s.cik != null ? String(s.cik) : null} />
          <Item label="Tipo de reporte" value={s.filer_type} />
          <Item label="Cierre fiscal" value={fiscalYearEnd(s.fiscal_year_end)} />
          <Item
            label="Sitio web"
            value={
              s.website ? (
                <a
                  href={s.website}
                  target="_blank"
                  rel="noreferrer"
                  className="text-accent underline"
                >
                  {s.website.replace(/^https?:\/\//, '')}
                </a>
              ) : null
            }
          />
        </dl>
        <p className="mt-3 text-xs text-ink-muted">
          Descripción, sede y empleados llegan con el proveedor de perfiles (Finnhub, fase 2).
          Próximos eventos: fase 2.
        </p>
      </Card>
      <Sources sources={s.sources} />
    </div>
  )
}

function Item({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-ink-2">{label}</dt>
      <dd className="text-ink">{value ?? <span className="text-ink-muted">—</span>}</dd>
    </div>
  )
}
