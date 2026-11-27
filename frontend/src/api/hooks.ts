import { keepPreviousData, useQuery } from '@tanstack/react-query'

import {
  getJson,
  type CompanySummary,
  type DataStatus,
  type Financials,
  type Glossary,
  type Interval,
  type PeriodKind,
  type PriceRange,
  type PriceSeries,
  type Ratios,
  type Risk,
  type SearchOut,
} from './client'

// Datos de cierre diario: no hace falta refrescar seguido.
const STALE = 5 * 60_000

export function useSearch(query: string) {
  const q = query.trim()
  return useQuery({
    queryKey: ['search', q],
    queryFn: ({ signal }) => getJson<SearchOut>('/search', { q, limit: 8 }, signal),
    enabled: q.length >= 1,
    staleTime: STALE,
    placeholderData: keepPreviousData,
  })
}

export function useSummary(ticker: string) {
  return useQuery({
    queryKey: ['summary', ticker],
    queryFn: ({ signal }) =>
      getJson<CompanySummary>(
        `/companies/${encodeURIComponent(ticker)}/summary`,
        undefined,
        signal,
      ),
    staleTime: STALE,
  })
}

export function usePrices(
  ticker: string,
  range: PriceRange,
  interval: Interval,
  indicators: string[],
) {
  return useQuery({
    queryKey: ['prices', ticker, range, interval, [...indicators].sort()],
    queryFn: ({ signal }) =>
      getJson<PriceSeries>(
        `/companies/${encodeURIComponent(ticker)}/prices`,
        { range, interval, indicators },
        signal,
      ),
    staleTime: STALE,
    placeholderData: keepPreviousData,
  })
}

export function useFinancials(ticker: string, period: PeriodKind) {
  return useQuery({
    queryKey: ['financials', ticker, period],
    queryFn: ({ signal }) =>
      getJson<Financials>(
        `/companies/${encodeURIComponent(ticker)}/financials`,
        { period },
        signal,
      ),
    staleTime: STALE,
    placeholderData: keepPreviousData,
  })
}

export function useRatios(ticker: string) {
  return useQuery({
    queryKey: ['ratios', ticker],
    queryFn: ({ signal }) =>
      getJson<Ratios>(`/companies/${encodeURIComponent(ticker)}/ratios`, undefined, signal),
    staleTime: STALE,
  })
}

export function useRisk(ticker: string, years: number) {
  return useQuery({
    queryKey: ['risk', ticker, years],
    queryFn: ({ signal }) =>
      getJson<Risk>(`/companies/${encodeURIComponent(ticker)}/risk`, { years }, signal),
    staleTime: STALE,
    placeholderData: keepPreviousData,
  })
}

export function useDataStatus() {
  return useQuery({
    queryKey: ['data-status'],
    queryFn: ({ signal }) => getJson<DataStatus>('/data-status', undefined, signal),
    refetchInterval: 60_000,
  })
}

/** Glosario: texto fijo del backend, no cambia mientras corre la app. */
export function useGlossary() {
  return useQuery({
    queryKey: ['glossary'],
    queryFn: ({ signal }) => getJson<Glossary>('/glossary', undefined, signal),
    staleTime: Infinity,
  })
}
