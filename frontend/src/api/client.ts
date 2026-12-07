import type { components } from './schema'

type Schemas = components['schemas']

export type Health = Schemas['HealthOut']
export type SearchOut = Schemas['SearchOut']
export type CompanySummary = Schemas['CompanySummary']
export type PriceSeries = Schemas['PriceSeriesOut']
export type Financials = Schemas['FinancialsOut']
export type Ratios = Schemas['RatiosOut']
export type RatioMetric = Schemas['RatioOut']
export type Risk = Schemas['RiskOut']
export type Scores = Schemas['ScoresOut']
export type Valuation = Schemas['ValuationOut']
export type DcfInput = Schemas['DcfInput']
export type DcfOut = Schemas['DcfOut']
export type ValuationRange = Schemas['RangeOut']
export type Scenario = Schemas['ScenarioOut']
export type Piotroski = Schemas['PiotroskiOut']
export type Altman = Schemas['AltmanOut']
export type Beneish = Schemas['BeneishOut']
export type DataStatus = Schemas['DataStatusOut']
export type Metric = Schemas['MetricOut']
export type SourceInfo = Schemas['SourceInfo']
export type SignalSummary = Schemas['SignalSummary']
export type Glossary = Schemas['GlossaryOut']
export type GlossaryEntry = Schemas['GlossaryEntryOut']
export type Watchlist = Schemas['WatchlistOut']
export type WatchlistItem = Schemas['WatchlistItemOut']
export type WatchlistAdd = Schemas['WatchlistAdd']
export type WatchlistPatch = Schemas['WatchlistPatch']
export type Tag = Schemas['TagOut']
export type TagIn = Schemas['TagIn']
export type TagPatch = Schemas['TagPatch']
export type ScreenerMeta = Schemas['ScreenerMetaOut']
export type FieldDef = Schemas['FieldOut']
export type Preset = Schemas['PresetOut']
export type SavedScreen = Schemas['SavedScreenOut']
export type SavedScreenIn = Schemas['SavedScreenIn']
export type ScreenFilter = Preset['filters'][number]
export type RangeFilter = Schemas['RangeFilter']
export type InFilter = Schemas['InFilter']
export type ScreenSort = Schemas['ScreenSort']
export type Jobs = Schemas['JobsOut']
export type JobRun = Schemas['JobRunOut']
export type RefreshRequest = Schemas['RefreshRequestOut']
export type QuoteSettings = Schemas['QuoteSettingsOut']
export type WatchlistIntraday = Schemas['WatchlistIntradayOut']
export type IntradaySeries = Schemas['IntradaySeriesOut']
export type IntradayRange = WatchlistIntraday['range']
export type Peers = Schemas['PeersOut']
export type Compare = Schemas['CompareOut']
export type CompareRow = Schemas['CompareRowOut']
export type CompareMetric = Schemas['CompareMetricOut']
export type CompareGroup = Schemas['CompareGroupOut']
export type LoadResult = Schemas['LoadOut']
export type Performance = Schemas['PerformanceOut']
export type PerformanceRange = Performance['range']
export type Comparable = Schemas['ComparableOut']
export type Analysts = Schemas['AnalystsOut']
export type Ownership = Schemas['OwnershipOut']
export type InsiderTrade = Schemas['InsiderTradeOut']
export type CompanyEvents = Schemas['EventsOut']
export type CompanyEvent = Schemas['EventOut']
export type CompanyNews = Schemas['NewsOut']
export type NewsItem = Schemas['NewsItemOut']
export type NewsSentiment = Schemas['NewsSentimentOut']
export type Market = Schemas['MarketOut']
export type MarketQuote = Schemas['QuoteOut']
export type MacroSeriesView = Schemas['MacroOut']
export type MacroRange = Market['macro_range']
export type ChartEvents = Schemas['ChartEventsOut']
export type ChartEvent = Schemas['ChartEventOut']
export type PriceLevel = Schemas['LevelOut']
export type FibonacciLevels = Schemas['FibonacciOut']
export type Portfolio = Schemas['PortfolioOut']
export type Position = Schemas['PositionOut']
export type Transaction = Schemas['TransactionOut']
export type TransactionIn = Schemas['TransactionIn']
export type TransactionKind = Transaction['type']
export type PortfolioAnalysis = Schemas['PortfolioAnalysisOut']
export type Allocation = Schemas['AllocationOut']
export type PortfolioDividends = Schemas['PortfolioDividendsOut']
export type DividendRow = Schemas['DividendRowOut']
export type DividendTicker = Schemas['DividendTickerOut']
export type ImportResult = Schemas['ImportOut']
export type ImportRow = Schemas['ImportRowOut']
export type AlertRules = Schemas['AlertRulesOut']
export type AlertRule = Schemas['AlertRuleOut']
export type AlertRuleIn = Schemas['AlertRuleIn']
export type AlertRulePatch = Schemas['AlertRulePatch']
export type AlertState = Schemas['AlertStateOut']
export type AlertEvents = Schemas['AlertEventsOut']
export type AlertEvent = Schemas['AlertEventOut']
export type AlertKind = AlertRule['kind']
export type AlertScope = AlertRule['scope']
export type Unread = Schemas['UnreadOut']
export type TelegramTest = Schemas['TelegramTestOut']
export type Backtest = Schemas['BacktestOut']
export type BacktestLine = Schemas['BacktestLineOut']
export type BacktestTrade = Schemas['BacktestTradeOut']
export type BacktestRebalance = Schemas['BacktestRebalanceOut']
export type SmaBacktestIn = Schemas['SmaBacktestIn']
export type ScreenBacktestIn = Schemas['ScreenBacktestIn']
export type BacktestIn = SmaBacktestIn | ScreenBacktestIn
export type BacktestFrequency = ScreenBacktestIn['frequency']
export type PriceRange = PriceSeries['range']
export type Interval = PriceSeries['interval']
export type PeriodKind = Financials['period']

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

type Params = Record<string, string | number | boolean | string[] | undefined>

function buildQuery(params?: Params): string {
  if (!params) return ''
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined) continue
    if (Array.isArray(value)) {
      // Lista vacía = parámetro vacío, para distinguirla de "usar el valor por defecto".
      if (value.length === 0) search.append(key, '')
      value.forEach((v) => {
        search.append(key, v)
      })
    } else search.append(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

function detailOf(body: unknown): string | null {
  if (typeof body !== 'object' || body === null || !('detail' in body)) return null
  const detail = body.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((d: unknown) => (typeof d === 'object' && d !== null && 'msg' in d ? String(d.msg) : ''))
      .filter(Boolean)
      .join('; ')
  }
  return null
}

async function failure(res: Response): Promise<ApiError> {
  let message = `La API respondió ${String(res.status)}`
  try {
    message = detailOf(await res.json()) ?? message
  } catch {
    // cuerpo vacío o no JSON
  }
  return new ApiError(res.status, message)
}

export async function getJson<T>(path: string, params?: Params, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`/api${path}${buildQuery(params)}`, {
    signal,
    headers: { Accept: 'application/json' },
  })
  if (!res.ok) throw await failure(res)
  return (await res.json()) as T
}

/** POST, PUT, PATCH o DELETE con cuerpo JSON. Una respuesta 204 devuelve `undefined`. */
export async function sendJson<T>(
  method: 'POST' | 'PUT' | 'PATCH' | 'DELETE',
  path: string,
  body?: unknown,
): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) throw await failure(res)
  return (res.status === 204 ? undefined : await res.json()) as T
}
