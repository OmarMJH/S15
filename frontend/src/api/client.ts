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
export type DataStatus = Schemas['DataStatusOut']
export type Metric = Schemas['MetricOut']
export type SourceInfo = Schemas['SourceInfo']
export type SignalSummary = Schemas['SignalSummary']
export type Glossary = Schemas['GlossaryOut']
export type GlossaryEntry = Schemas['GlossaryEntryOut']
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

export async function getJson<T>(path: string, params?: Params, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`/api${path}${buildQuery(params)}`, {
    signal,
    headers: { Accept: 'application/json' },
  })
  if (!res.ok) {
    let message = `La API respondió ${String(res.status)}`
    try {
      message = detailOf(await res.json()) ?? message
    } catch {
      // cuerpo vacío o no JSON
    }
    throw new ApiError(res.status, message)
  }
  return (await res.json()) as T
}
