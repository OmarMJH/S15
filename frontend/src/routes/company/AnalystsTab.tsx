import { useMemo, useState } from 'react'

import type {
  Analysts,
  CompanyEvents,
  InsiderTrade,
  NewsSentiment,
  Ownership,
} from '../../api/client'
import { useAnalysts, useCompanyEvents, useCompanyNews, useOwnership } from '../../api/hooks'
import { EChart } from '../../components/charts/EChart'
import { GlossaryLink } from '../../components/glossary'
import { Card, ErrorState, Loading, Notices, Toggle } from '../../components/ui'
import { DateText, Sources } from '../../components/values'
import { cx } from '../../lib/cx'
import { abbreviate, formatChange, formatDate, formatDateTime, formatValue } from '../../lib/format'
import { useChartColors } from '../../lib/theme-context'
import { useTicker } from '../useTicker'
import {
  dividendsOption,
  formatSigned,
  insiderMonthsOption,
  newsSentimentOption,
  recommendationsOption,
  shortInterestOption,
  surprisesOption,
} from './analysts/charts'

const usd = (v: number | null | undefined) => formatValue(v, 'per_share')
const pct = (v: number | null | undefined) => formatValue(v, 'percent')

export function AnalystsTab() {
  const ticker = useTicker()
  const analysts = useAnalysts(ticker)
  const events = useCompanyEvents(ticker)
  const ownership = useOwnership(ticker)
  const news = useCompanyNews(ticker)

  if (analysts.isPending) return <Loading label="Consultando analistas…" />
  if (analysts.error) return <ErrorState error={analysts.error} />
  const a = analysts.data
  if (!a.available) {
    return (
      <div className="space-y-4">
        <div className="rounded-lg border border-line bg-surface p-6 text-sm text-ink-2">
          {a.note}
        </div>
        {events.data && <EventsCard data={events.data} />}
      </div>
    )
  }
  return (
    <div className="space-y-4">
      <Notices
        items={[
          ...a.warnings,
          ...(ownership.data?.warnings ?? []),
          ...(events.data?.warnings ?? []),
          ...(news.data?.warnings ?? []),
        ]}
      />
      <div className="grid gap-4 lg:grid-cols-2">
        <TargetCard data={a} />
        <RecommendationsCard data={a} />
      </div>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
        <SurprisesCard data={a} />
        {events.data ? <EventsCard data={events.data} /> : <Loading />}
      </div>
      <EstimatesCard data={a} />
      {ownership.isPending ? (
        <Loading label="Consultando insiders e institucionales…" />
      ) : ownership.error ? (
        <ErrorState error={ownership.error} />
      ) : (
        <OwnershipSection data={ownership.data} />
      )}
      {events.data && events.data.dividends_by_year.length > 0 && (
        <DividendsCard data={events.data} />
      )}
      <NewsCard ticker={ticker} />
      <Sources
        sources={[
          ...a.sources,
          ...(ownership.data?.sources ?? []),
          ...(events.data?.sources ?? []).slice(0, 1),
          ...(news.data?.sources ?? []),
        ]}
      />
    </div>
  )
}

function Empty({ children }: { children: string }) {
  return <p className="py-6 text-sm text-ink-2">{children}</p>
}

// --- Precio objetivo ----------------------------------------------------------------------

function TargetCard({ data }: { data: Analysts }) {
  const t = data.price_target
  const price = data.price
  return (
    <Card
      title={
        <>
          Precio objetivo de los analistas
          <GlossaryLink metric="price_target" />
        </>
      }
    >
      {t?.low == null || t.high == null || price == null ? (
        <Empty>Sin precio objetivo publicado.</Empty>
      ) : (
        <TargetBar low={t.low} high={t.high} mean={t.mean} median={t.median} price={price} />
      )}
      {t && (
        <p className="mt-3 text-sm text-ink-2">
          Promedio <strong className="text-ink">{usd(t.mean)}</strong>
          {t.upside_mean != null && (
            <>
              {' '}
              (
              <span className={t.upside_mean >= 0 ? 'text-up' : 'text-down'}>
                {formatChange(t.upside_mean)}
              </span>{' '}
              vs. el precio)
            </>
          )}
          {t.analysts != null && ` · ${String(t.analysts)} analistas`} · al{' '}
          <DateText iso={t.as_of} />
        </p>
      )}
    </Card>
  )
}

function TargetBar({
  low,
  high,
  mean,
  median,
  price,
}: {
  low: number
  high: number
  mean: number | null
  median: number | null
  price: number
}) {
  const min = Math.min(low, price) * 0.97
  const max = Math.max(high, price) * 1.03
  const at = (v: number) => `${String(((v - min) / (max - min)) * 100)}%`
  const markers = [
    { value: price, label: `Precio ${usd(price)}`, cls: 'bg-ink', top: true },
    ...(mean != null
      ? [{ value: mean, label: `Promedio ${usd(mean)}`, cls: 'bg-accent', top: false }]
      : []),
  ]
  return (
    <div className="pt-6 pb-6">
      <div
        className="relative h-2 rounded-full bg-surface-2"
        role="img"
        aria-label={`Rango de precio objetivo de ${usd(low)} a ${usd(high)}; precio actual ${usd(price)}${mean != null ? `; promedio ${usd(mean)}` : ''}${median != null ? `; mediana ${usd(median)}` : ''}`}
      >
        <div
          className="absolute h-2 rounded-full bg-accent/30"
          style={{ left: at(low), width: `${String(((high - low) / (max - min)) * 100)}%` }}
        />
        {markers.map((m) => (
          <div key={m.label} className="absolute top-1/2" style={{ left: at(m.value) }}>
            <div className={cx('h-4 w-1 -translate-x-1/2 -translate-y-1/2 rounded', m.cls)} />
            <span
              className={cx(
                'absolute -translate-x-1/2 whitespace-nowrap text-xs text-ink-2',
                m.top ? '-top-6' : 'top-3',
              )}
            >
              {m.label}
            </span>
          </div>
        ))}
      </div>
      <div className="mt-6 flex justify-between text-xs text-ink-muted">
        <span>Mínimo {usd(low)}</span>
        {median != null && <span>Mediana {usd(median)}</span>}
        <span>Máximo {usd(high)}</span>
      </div>
    </div>
  )
}

// --- Recomendaciones y sorpresas ----------------------------------------------------------

function RecommendationsCard({ data }: { data: Analysts }) {
  const colors = useChartColors()
  const option = useMemo(
    () => recommendationsOption(colors, data.recommendations),
    [colors, data.recommendations],
  )
  const last = data.recommendations.at(-1)
  return (
    <Card
      title={
        <>
          Recomendaciones por mes
          <GlossaryLink metric="recommendations" />
        </>
      }
    >
      {last ? (
        <>
          <EChart option={option} height={220} label="Recomendaciones de los analistas por mes" />
          <p className="mt-1 text-xs text-ink-muted">
            Último mes: {last.strong_buy + last.buy} de compra, {last.hold} de mantener y{' '}
            {last.sell + last.strong_sell} de venta.
          </p>
        </>
      ) : (
        <Empty>Sin recomendaciones.</Empty>
      )}
    </Card>
  )
}

function SurprisesCard({ data }: { data: Analysts }) {
  const colors = useChartColors()
  const option = useMemo(() => surprisesOption(colors, data.surprises), [colors, data.surprises])
  const beats = data.surprises.filter((s) => (s.surprise_pct ?? 0) > 0).length
  return (
    <Card
      title={
        <>
          Sorpresas de EPS
          <GlossaryLink metric="eps_surprise" />
        </>
      }
    >
      {data.surprises.length ? (
        <>
          <EChart option={option} height={220} label="EPS real contra estimado por trimestre" />
          <p className="mt-1 text-xs text-ink-muted">
            Superó el estimado en {beats} de {data.surprises.length} trimestres. Círculo vacío:
            estimado; lleno: real.
          </p>
        </>
      ) : (
        <Empty>Sin reportes con estimado.</Empty>
      )}
    </Card>
  )
}

// --- Eventos ------------------------------------------------------------------------------

export function EventsCard({ data, compact = false }: { data: CompanyEvents; compact?: boolean }) {
  return (
    <Card
      title={
        <>
          Próximos eventos
          <GlossaryLink metric="events" />
        </>
      }
    >
      {data.upcoming.length ? (
        <ul className="space-y-2 text-sm">
          {data.upcoming.map((e) => (
            <li key={`${e.date}-${e.type}`} className="flex gap-3">
              <span className="w-20 shrink-0 font-medium text-ink">{formatDate(e.date)}</span>
              <span>
                {e.label}
                {e.detail && <span className="block text-xs text-ink-2">{e.detail}</span>}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <Empty>Sin eventos anunciados.</Empty>
      )}
      {!compact && data.recent.length > 0 && (
        <>
          <h3 className="mt-4 text-xs font-semibold uppercase tracking-wide text-ink-2">
            Último año
          </h3>
          <ul className="mt-2 space-y-1.5 text-sm">
            {data.recent.map((e) => (
              <li key={`${e.date}-${e.type}`} className="flex gap-3 text-ink-2">
                <span className="w-20 shrink-0">{formatDate(e.date)}</span>
                <span>
                  {e.label}
                  {e.detail && ` · ${e.detail}`}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  )
}

// --- Estimados ----------------------------------------------------------------------------

function EstimatesCard({ data }: { data: Analysts }) {
  if (!data.estimates.length) return null
  const range = (lo: number | null, hi: number | null, f: (v: number) => string) =>
    lo != null && hi != null ? `${f(lo)} – ${f(hi)}` : '—'
  const money = (v: number) => `$${abbreviate(v)}`
  return (
    <Card
      title={
        <>
          Estimados del consenso
          <GlossaryLink metric="estimates" />
        </>
      }
    >
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <caption className="sr-only">Estimados de EPS e ingresos y sus revisiones</caption>
          <thead>
            <tr className="border-b border-line text-right text-xs text-ink-2">
              <th scope="col" className="py-1.5 text-left font-medium">
                Periodo
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                EPS estimado
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Rango
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Crec. vs. año anterior
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Hace 90 días
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Revisiones 30 días
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Ingresos estimados
              </th>
              <th scope="col" className="px-2 py-1.5 font-medium">
                Analistas
              </th>
            </tr>
          </thead>
          <tbody>
            {data.estimates.map((e) => {
              const before = e.trend['90d']
              const up = e.revisions.up_30d
              const down = e.revisions.down_30d
              return (
                <tr key={e.period} className="border-b border-line/60 text-right last:border-0">
                  <th scope="row" className="py-1.5 text-left font-normal">
                    {e.label}
                  </th>
                  <td className="px-2 py-1.5 font-medium">{usd(e.eps_avg)}</td>
                  <td className="px-2 py-1.5">{range(e.eps_low, e.eps_high, usd)}</td>
                  <td className="px-2 py-1.5">
                    {e.eps_growth != null ? formatChange(e.eps_growth) : '—'}
                  </td>
                  <td className="px-2 py-1.5">
                    {usd(before)}
                    {before != null && e.eps_avg != null && before !== e.eps_avg && (
                      <span className={e.eps_avg > before ? 'text-up' : 'text-down'}>
                        {' '}
                        {e.eps_avg > before ? '▲' : '▼'}
                      </span>
                    )}
                  </td>
                  <td className="px-2 py-1.5">
                    {up == null && down == null
                      ? '—'
                      : `▲ ${String(up ?? 0)} · ▼ ${String(down ?? 0)}`}
                  </td>
                  <td className="px-2 py-1.5">
                    {e.revenue_avg != null ? money(e.revenue_avg) : '—'}
                  </td>
                  <td className="px-2 py-1.5">{e.eps_analysts ?? '—'}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-xs text-ink-muted">
        Consenso al {data.estimates_as_of ? formatDate(data.estimates_as_of) : '—'}. «Hace 90 días»
        muestra hacia dónde se ha movido el estimado: ▲ los analistas lo subieron.
      </p>
    </Card>
  )
}

// --- Insiders, institucionales y short interest -------------------------------------------

function OwnershipSection({ data }: { data: Ownership }) {
  if (!data.available) return null
  return (
    <>
      <InsidersCard data={data} />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]">
        <InstitutionsCard data={data} />
        <ShortCard data={data} />
      </div>
    </>
  )
}

function InsidersCard({ data }: { data: Ownership }) {
  const colors = useChartColors()
  const [marketOnly, setMarketOnly] = useState(true)
  const option = useMemo(
    () => insiderMonthsOption(colors, data.insider_months),
    [colors, data.insider_months],
  )
  const rows = data.insiders.filter((t) => !marketOnly || t.code === 'P' || t.code === 'S')
  const bought = data.insider_months.reduce((s, m) => s + m.bought, 0)
  const sold = data.insider_months.reduce((s, m) => s + m.sold, 0)
  return (
    <Card
      title={
        <>
          Insiders (Formulario 4)
          <GlossaryLink metric="insiders" />
        </>
      }
      actions={
        <Toggle
          label="Solo compras y ventas en mercado"
          checked={marketOnly}
          onChange={setMarketOnly}
        />
      }
    >
      {data.insiders.length === 0 ? (
        <Empty>Sin movimientos de insiders en los últimos 2 años.</Empty>
      ) : (
        <>
          <EChart
            option={option}
            height={200}
            label="Compras y ventas de insiders en mercado por mes"
          />
          <p className="mt-1 text-xs text-ink-muted">
            24 meses: compraron ${abbreviate(bought)} y vendieron ${abbreviate(sold)} en mercado.
            Las ventas suelen ser planes programados o impuestos; las compras dicen más.
          </p>
          <InsiderTable rows={rows} />
        </>
      )}
    </Card>
  )
}

function InsiderTable({ rows }: { rows: InsiderTrade[] }) {
  if (!rows.length) return <Empty>Sin compras ni ventas en mercado.</Empty>
  return (
    <div className="mt-3 max-h-96 overflow-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">Movimientos de insiders</caption>
        <thead className="sticky top-0 bg-surface">
          <tr className="border-b border-line text-right text-xs text-ink-2">
            <th scope="col" className="py-1.5 text-left font-medium">
              Fecha
            </th>
            <th scope="col" className="px-2 py-1.5 text-left font-medium">
              Persona
            </th>
            <th scope="col" className="px-2 py-1.5 text-left font-medium">
              Tipo
            </th>
            <th scope="col" className="px-2 py-1.5 font-medium">
              Acciones
            </th>
            <th scope="col" className="px-2 py-1.5 font-medium">
              Precio
            </th>
            <th scope="col" className="px-2 py-1.5 font-medium">
              Valor
            </th>
            <th scope="col" className="px-2 py-1.5 font-medium">
              Tenencia después
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((t, i) => (
            <tr
              key={`${t.filing_date}-${t.name}-${String(i)}`}
              className="border-b border-line/60 text-right"
            >
              <td className="whitespace-nowrap py-1.5 text-left">
                {formatDate(t.transaction_date ?? t.filing_date)}
              </td>
              <td className="px-2 py-1.5 text-left">
                {t.name}
                {t.title && <span className="block text-xs text-ink-muted">{t.title}</span>}
              </td>
              <td className="px-2 py-1.5 text-left">
                <span className={t.code === 'P' ? 'text-up' : t.code === 'S' ? 'text-down' : ''}>
                  {t.code === 'P' ? '▲ ' : t.code === 'S' ? '▼ ' : ''}
                  {t.code_label}
                </span>
                {t.derivative && <span className="block text-xs text-ink-muted">derivado</span>}
              </td>
              <td className="px-2 py-1.5">{formatValue(Math.abs(t.shares), 'shares')}</td>
              <td className="px-2 py-1.5">{usd(t.price)}</td>
              <td className="px-2 py-1.5">{t.value != null ? `$${abbreviate(t.value)}` : '—'}</td>
              <td className="px-2 py-1.5">{formatValue(t.shares_after, 'shares')}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function InstitutionsCard({ data }: { data: Ownership }) {
  const s = data.summary
  return (
    <Card
      title={
        <>
          Institucionales
          <GlossaryLink metric="institutional" />
        </>
      }
    >
      {s && (
        <dl className="mb-3 grid grid-cols-3 gap-2 text-sm">
          <div>
            <dt className="text-xs text-ink-2">En instituciones</dt>
            <dd className="text-lg font-semibold">{pct(s.institutions_pct)}</dd>
          </div>
          <div>
            <dt className="text-xs text-ink-2">En insiders</dt>
            <dd className="text-lg font-semibold">{pct(s.insiders_pct)}</dd>
          </div>
          <div>
            <dt className="text-xs text-ink-2">Instituciones</dt>
            <dd className="text-lg font-semibold">
              {s.institutions_count != null ? s.institutions_count.toLocaleString('es-MX') : '—'}
            </dd>
          </div>
        </dl>
      )}
      {data.holders.length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">Principales tenedores institucionales</caption>
            <thead>
              <tr className="border-b border-line text-right text-xs text-ink-2">
                <th scope="col" className="py-1.5 text-left font-medium">
                  Tenedor
                </th>
                <th scope="col" className="px-2 py-1.5 font-medium">
                  % de las acciones
                </th>
                <th scope="col" className="px-2 py-1.5 font-medium">
                  Valor
                </th>
                <th scope="col" className="px-2 py-1.5 font-medium">
                  Cambio en el trimestre
                </th>
              </tr>
            </thead>
            <tbody>
              {data.holders.map((h) => (
                <tr key={h.holder} className="border-b border-line/60 text-right last:border-0">
                  <th scope="row" className="py-1.5 text-left font-normal">
                    {h.holder}
                  </th>
                  <td className="px-2 py-1.5">{pct(h.pct_outstanding)}</td>
                  <td className="px-2 py-1.5">
                    {h.value != null ? `$${abbreviate(h.value)}` : '—'}
                  </td>
                  <td className="px-2 py-1.5">
                    {h.change != null ? (
                      <span className={h.change >= 0 ? 'text-up' : 'text-down'}>
                        {formatChange(h.change)}
                      </span>
                    ) : (
                      '—'
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2 text-xs text-ink-muted">
            Reportes 13F al {formatDate(data.holders[0].report_date)} (llegan ~45 días después del
            trimestre).
          </p>
        </div>
      ) : (
        <Empty>Sin tenedores institucionales reportados.</Empty>
      )}
    </Card>
  )
}

function ShortCard({ data }: { data: Ownership }) {
  const colors = useChartColors()
  const shorts = data.short_interest
  const option = useMemo(
    () => shortInterestOption(colors, data.short_interest),
    [colors, data.short_interest],
  )
  const last = shorts.at(-1)
  return (
    <Card
      title={
        <>
          Short interest
          <GlossaryLink metric="short_interest" />
        </>
      }
    >
      {last ? (
        <>
          <dl className="mb-3 grid grid-cols-2 gap-2 text-sm">
            <div>
              <dt className="text-xs text-ink-2">% del float en corto</dt>
              <dd className="text-lg font-semibold">{pct(last.pct_float)}</dd>
            </div>
            <div>
              <dt className="text-xs text-ink-2">Días para cubrir</dt>
              <dd className="text-lg font-semibold">
                {last.days_to_cover != null ? last.days_to_cover.toFixed(1) : '—'}
              </dd>
            </div>
          </dl>
          {shorts.length > 1 && (
            <EChart
              option={option}
              height={160}
              label="Acciones en corto por fecha de liquidación"
            />
          )}
          <p className="mt-1 text-xs text-ink-muted">
            Liquidación del {formatDate(last.settlement_date)} (FINRA, cada quincena). La historia
            se acumula con cada consulta.
          </p>
        </>
      ) : (
        <Empty>Sin datos de short interest.</Empty>
      )}
    </Card>
  )
}

// --- Dividendos y noticias ----------------------------------------------------------------

function DividendsCard({ data }: { data: CompanyEvents }) {
  const colors = useChartColors()
  const option = useMemo(
    () => dividendsOption(colors, data.dividends_by_year),
    [colors, data.dividends_by_year],
  )
  return (
    <Card
      title={
        <>
          Dividendo por acción por año
          <GlossaryLink metric="dps_growth" />
        </>
      }
    >
      <EChart option={option} height={220} label="Dividendo por acción pagado en cada año" />
      <p className="mt-1 text-xs text-ink-muted">
        Suma de los dividendos pagados en cada año calendario, ajustados por splits. La etiqueta es
        el crecimiento contra el año anterior.
      </p>
    </Card>
  )
}

const NEWS_SHOWN = 12

const TONES = {
  positiva: { icon: '▲', label: 'Positiva', cls: 'text-up' },
  neutral: { icon: '●', label: 'Neutral', cls: 'text-ink-muted' },
  negativa: { icon: '▼', label: 'Negativa', cls: 'text-down' },
} as const

function scoreClass(value: number | null | undefined): string {
  if (value == null || Math.abs(value) < 0.1) return 'text-ink'
  return value > 0 ? 'text-up' : 'text-down'
}

function SentimentWindow({
  title,
  data,
  minNews,
}: {
  title: string
  data: NewsSentiment['week']
  minNews: number
}) {
  return (
    <div>
      <p className="text-xs text-ink-2">{title}</p>
      <p className={cx('text-2xl font-semibold', scoreClass(data.average))}>
        {data.average == null ? (
          <span
            className="text-ink-muted"
            title={`N/A: menos de ${String(minNews)} titulares que la mencionen`}
          >
            N/A
          </span>
        ) : (
          formatSigned(data.average)
        )}
      </p>
      <p className="text-xs text-ink-muted">
        {data.count} titular{data.count === 1 ? '' : 'es'}
      </p>
      <p className="text-xs whitespace-nowrap">
        <span className="text-up">▲ {data.positive}</span>
        <span className="text-ink-muted"> · ● {data.neutral} · </span>
        <span className="text-down">▼ {data.negative}</span>
      </p>
    </div>
  )
}

function SentimentSummary({ ticker, s }: { ticker: string; s: NewsSentiment }) {
  const colors = useChartColors()
  // Sin los días vacíos del principio (antes de que hubiera noticias guardadas), con un mínimo
  // de una semana.
  const option = useMemo(() => {
    const first = s.daily.findIndex((d) => d.count > 0)
    const start = Math.max(0, Math.min(first, s.daily.length - 7))
    return newsSentimentOption(colors, s.daily.slice(start))
  }, [colors, s.daily])
  return (
    <div className="mb-3 space-y-2 border-b border-line pb-3">
      {s.note && (
        <p role="status" className="text-xs text-warn">
          {s.note}
        </p>
      )}
      <div className="grid grid-cols-2 gap-3 sm:max-w-md">
        <SentimentWindow title="Sentimiento 7 días" data={s.week} minNews={s.min_news} />
        <SentimentWindow title="Sentimiento 30 días" data={s.month} minNews={s.min_news} />
      </div>
      {s.month.count > 0 && (
        <EChart option={option} height={170} label="Titulares por día según su tono" />
      )}
      <p className="text-xs text-ink-muted">
        Puntaje de -1 (todo negativo) a 1 (todo positivo), calculado por un modelo de lenguaje (
        {s.model}) con cada titular. Solo cuentan los que mencionan a {ticker} ({s.names.join(', ')}
        ): {s.mentioning} de {s.total} en 30 días.
      </p>
    </div>
  )
}

function NewsCard({ ticker }: { ticker: string }) {
  const [onlyMentions, setOnlyMentions] = useState(false)
  const { data, isPending } = useCompanyNews(ticker, onlyMentions)
  const [all, setAll] = useState(false)
  const items = data ? (all ? data.items : data.items.slice(0, NEWS_SHOWN)) : []
  const hidden = (data?.items.length ?? 0) - items.length
  return (
    <Card
      title={
        <>
          Noticias de {ticker} (30 días)
          <GlossaryLink metric="news_sentiment" />
        </>
      }
      actions={
        data && data.sentiment.mentioning < data.sentiment.total ? (
          <Toggle
            label={`Solo las que mencionan a ${ticker}`}
            checked={onlyMentions}
            onChange={setOnlyMentions}
          />
        ) : undefined
      }
    >
      {isPending ? (
        <Loading />
      ) : !data?.items.length ? (
        <Empty>Sin noticias recientes.</Empty>
      ) : (
        <>
          <SentimentSummary ticker={ticker} s={data.sentiment} />
          <ul className="divide-y divide-line/60" aria-label={`Noticias de ${ticker}`}>
            {items.map((n) => {
              const tone = n.sentiment ? TONES[n.sentiment] : null
              return (
                <li key={n.url} className="flex gap-2 py-2">
                  <span
                    className={cx('w-4 shrink-0 pt-0.5 text-center text-xs', tone?.cls)}
                    title={
                      tone
                        ? `${tone.label} (${formatSigned(n.sentiment_score ?? 0)})`
                        : 'Sin calificar'
                    }
                  >
                    <span aria-hidden>{tone?.icon ?? '–'}</span>
                    <span className="sr-only">{tone ? `${tone.label}:` : 'Sin calificar:'}</span>
                  </span>
                  <div className={cx('min-w-0', !n.mentions && 'opacity-70')}>
                    <a
                      href={n.url}
                      target="_blank"
                      rel="noreferrer noopener"
                      className="text-sm font-medium text-ink hover:text-accent hover:underline"
                    >
                      {n.headline}
                    </a>
                    <p className="text-xs text-ink-muted">
                      {[
                        n.publisher,
                        formatDateTime(n.published_at),
                        n.mentions ? null : `no menciona a ${ticker}`,
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    </p>
                    {n.summary && (
                      <p className="mt-0.5 line-clamp-2 text-xs text-ink-2">{n.summary}</p>
                    )}
                  </div>
                </li>
              )
            })}
          </ul>
        </>
      )}
      {hidden > 0 && (
        <button
          type="button"
          className="mt-2 text-sm text-accent underline"
          onClick={() => {
            setAll(true)
          }}
        >
          Ver las {data?.items.length} noticias
        </button>
      )}
    </Card>
  )
}
