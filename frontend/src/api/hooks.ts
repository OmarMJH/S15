import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  getJson,
  sendJson,
  type AlertEvents,
  type AlertRule,
  type AlertRuleIn,
  type AlertRulePatch,
  type AlertRules,
  type Backtest,
  type BacktestIn,
  type TelegramTest,
  type Unread,
  type CompanySummary,
  type DataStatus,
  type Financials,
  type Glossary,
  type Interval,
  type PeriodKind,
  type PriceRange,
  type PriceSeries,
  type Ratios,
  type QuoteSettings,
  type IntradayRange,
  type WatchlistIntraday,
  type RefreshRequest,
  type SavedScreen,
  type SavedScreenIn,
  type Risk,
  type DcfInput,
  type DcfOut,
  type Scenario,
  type Valuation,
  type Scores,
  type ScreenerMeta,
  type SearchOut,
  type Tag,
  type TagIn,
  type TagPatch,
  type Watchlist,
  type WatchlistAdd,
  type WatchlistItem,
  type WatchlistPatch,
  type Jobs,
  type Analysts,
  type ChartEvents,
  type Compare,
  type MacroRange,
  type Market,
  type CompanyEvents,
  type CompanyNews,
  type Ownership,
  type Peers,
  type Performance,
  type PerformanceRange,
  type ImportResult,
  type Portfolio,
  type PortfolioAnalysis,
  type PortfolioDividends,
  type Transaction,
  type TransactionIn,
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

export function useScores(ticker: string) {
  return useQuery({
    queryKey: ['scores', ticker],
    queryFn: ({ signal }) =>
      getJson<Scores>(`/companies/${encodeURIComponent(ticker)}/scores`, undefined, signal),
    staleTime: STALE,
  })
}

export function useValuation(ticker: string) {
  return useQuery({
    queryKey: ['valuation', ticker],
    queryFn: ({ signal }) =>
      getJson<Valuation>(`/companies/${encodeURIComponent(ticker)}/valuation`, undefined, signal),
    staleTime: STALE,
  })
}

/** DCF con los supuestos del formulario; `input = null` no consulta (se usa el precargado). */
export function useDcf(ticker: string, input: DcfInput | null) {
  return useQuery({
    queryKey: ['dcf', ticker, input],
    queryFn: () =>
      sendJson<DcfOut>('POST', `/companies/${encodeURIComponent(ticker)}/valuation/dcf`, input),
    enabled: input !== null,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  })
}

export function useScenarios(ticker: string) {
  return useQuery({
    queryKey: ['scenarios', ticker],
    queryFn: ({ signal }) =>
      getJson<Scenario[]>(
        `/companies/${encodeURIComponent(ticker)}/valuation/scenarios`,
        undefined,
        signal,
      ),
    staleTime: 60_000,
  })
}

export function useSaveScenario(ticker: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (body: { name: string; assumptions: DcfInput }) =>
      sendJson<Scenario>(
        'POST',
        `/companies/${encodeURIComponent(ticker)}/valuation/scenarios`,
        body,
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: ['scenarios', ticker] }),
  })
}

export function useDeleteScenario(ticker: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (id: number) =>
      sendJson<undefined>(
        'DELETE',
        `/companies/${encodeURIComponent(ticker)}/valuation/scenarios/${String(id)}`,
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: ['scenarios', ticker] }),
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

// --- Lista de interés --------------------------------------------------------------------

export function useWatchlist() {
  return useQuery({
    queryKey: ['watchlist'],
    queryFn: ({ signal }) => getJson<Watchlist>('/watchlist', undefined, signal),
    staleTime: 60_000,
  })
}

/** Barras de 15 min de la lista (vistas Día y Semana). Cuelga de `['watchlist']`, así que se
 * recarga con la lista al terminar cada job. */
export function useWatchlistIntraday(range: IntradayRange) {
  return useQuery({
    queryKey: ['watchlist', 'intraday', range],
    queryFn: ({ signal }) => getJson<WatchlistIntraday>('/watchlist/intraday', { range }, signal),
    staleTime: 60_000,
    placeholderData: keepPreviousData,
  })
}

/** Catálogo de campos y señales: fijo mientras corre la app. */
export function useScreenerMeta() {
  return useQuery({
    queryKey: ['screener-meta'],
    queryFn: ({ signal }) => getJson<ScreenerMeta>('/screener/meta', undefined, signal),
    staleTime: Infinity,
  })
}

function useWatchlistMutation<V, R>(fn: (vars: V) => Promise<R>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => client.invalidateQueries({ queryKey: ['watchlist'] }),
  })
}

export function useAddToWatchlist() {
  return useWatchlistMutation((body: WatchlistAdd) =>
    sendJson<WatchlistItem>('POST', '/watchlist', body),
  )
}

export function useUpdateWatchlistItem() {
  return useWatchlistMutation(({ ticker, ...body }: WatchlistPatch & { ticker: string }) =>
    sendJson<WatchlistItem>('PATCH', `/watchlist/${encodeURIComponent(ticker)}`, body),
  )
}

export function useRemoveFromWatchlist() {
  return useWatchlistMutation((ticker: string) =>
    sendJson<undefined>('DELETE', `/watchlist/${encodeURIComponent(ticker)}`),
  )
}

export function useCreateTag() {
  return useWatchlistMutation((body: TagIn) => sendJson<Tag>('POST', '/tags', body))
}

export function useUpdateTag() {
  return useWatchlistMutation(({ id, ...body }: TagPatch & { id: number }) =>
    sendJson<Tag>('PATCH', `/tags/${String(id)}`, body),
  )
}

export function useDeleteTag() {
  return useWatchlistMutation((id: number) => sendJson<undefined>('DELETE', `/tags/${String(id)}`))
}

// --- Filtros guardados del screener ------------------------------------------------------

export function useScreens() {
  return useQuery({
    queryKey: ['screens'],
    queryFn: ({ signal }) => getJson<SavedScreen[]>('/screens', undefined, signal),
    staleTime: 60_000,
  })
}

function useScreenMutation<V, R>(fn: (vars: V) => Promise<R>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => client.invalidateQueries({ queryKey: ['screens'] }),
  })
}

export function useSaveScreen() {
  return useScreenMutation((body: SavedScreenIn) => sendJson<SavedScreen>('POST', '/screens', body))
}

export function useReplaceScreen() {
  return useScreenMutation(({ id, ...body }: SavedScreenIn & { id: number }) =>
    sendJson<SavedScreen>('PUT', `/screens/${String(id)}`, body),
  )
}

export function useDeleteScreen() {
  return useScreenMutation((id: number) => sendJson<undefined>('DELETE', `/screens/${String(id)}`))
}

// --- Jobs --------------------------------------------------------------------------------

/** Estado de los jobs; mientras hay una solicitud en curso se consulta cada 3 s. */
/** Huella de las últimas ejecuciones terminadas: cambia cuando el worker termina un job. */
function finishedRuns(jobs: Jobs): string {
  return jobs.jobs.map((j) => j.last_run?.finished_at ?? '').join('|')
}

export function useJobs() {
  const client = useQueryClient()
  return useQuery({
    queryKey: ['jobs'],
    queryFn: async ({ signal }) => {
      const prev = client.getQueryData<Jobs>(['jobs'])
      const next = await getJson<Jobs>('/jobs', undefined, signal)
      // Al terminar una actualización, la lista trae datos nuevos.
      if (prev?.request && prev.request.state !== 'done' && next.request?.state === 'done') {
        void client.invalidateQueries({ queryKey: ['watchlist'] })
        void client.invalidateQueries({ queryKey: ['alerts'] })
      } else if (prev && finishedRuns(prev) !== finishedRuns(next)) {
        // Un job programado (por ejemplo, las cotizaciones de cada hora) trajo precios nuevos.
        void client.invalidateQueries({ queryKey: ['watchlist'] })
        void client.invalidateQueries({ queryKey: ['market'] })
      }
      return next
    },
    refetchInterval: (query) => {
      const state = query.state.data?.request?.state
      return state === 'queued' || state === 'running' ? 3_000 : 60_000
    },
  })
}

/** Cada cuánto se cotiza la lista con el mercado abierto (y si el mercado está abierto). */
export function useQuoteSettings() {
  return useQuery({
    queryKey: ['quote-settings'],
    queryFn: ({ signal }) => getJson<QuoteSettings>('/jobs/quotes', undefined, signal),
    refetchInterval: 60_000,
  })
}

export function useUpdateQuoteSettings() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (minutes: number) =>
      sendJson<QuoteSettings>('PUT', '/jobs/quotes', { interval_minutes: minutes }),
    onSuccess: (settings) => {
      client.setQueryData(['quote-settings'], settings)
      void client.invalidateQueries({ queryKey: ['jobs'] })
    },
  })
}

export function useRequestRefresh() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => sendJson<RefreshRequest>('POST', '/jobs/refresh'),
    onSuccess: (request) => {
      client.setQueryData<Jobs>(['jobs'], (prev) => (prev ? { ...prev, request } : prev))
    },
  })
}

// --- Pares y comparador (2.5) ------------------------------------------------------------

export function usePeers(ticker: string) {
  return useQuery({
    queryKey: ['peers', ticker],
    queryFn: ({ signal }) =>
      getJson<Peers>(`/companies/${encodeURIComponent(ticker)}/peers`, undefined, signal),
    staleTime: STALE,
    placeholderData: keepPreviousData,
  })
}

export function useSetPeers(ticker: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (symbols: string[]) =>
      sendJson<string[]>('PUT', `/companies/${encodeURIComponent(ticker)}/peers`, { symbols }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['peers', ticker] }),
  })
}

export function useResetPeers(ticker: string) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () =>
      sendJson<undefined>('DELETE', `/companies/${encodeURIComponent(ticker)}/peers`),
    onSuccess: () => client.invalidateQueries({ queryKey: ['peers', ticker] }),
  })
}

export function useCompare(tickers: string[]) {
  return useQuery({
    queryKey: ['compare', tickers],
    queryFn: ({ signal }) => getJson<Compare>('/compare', { tickers: tickers.join(',') }, signal),
    enabled: tickers.length > 0,
    staleTime: STALE,
    placeholderData: keepPreviousData,
  })
}

export function usePerformance(tickers: string[], range: PerformanceRange, enabled = true) {
  return useQuery({
    queryKey: ['performance', tickers, range],
    queryFn: ({ signal }) =>
      getJson<Performance>('/compare/performance', { tickers: tickers.join(','), range }, signal),
    enabled: enabled && tickers.length > 0,
    staleTime: STALE,
    placeholderData: keepPreviousData,
  })
}

// --- Analistas, insiders, eventos y noticias (2.6) ----------------------------------------

function companyQuery<T>(ticker: string, path: string) {
  return {
    queryKey: [path, ticker],
    queryFn: ({ signal }: { signal: AbortSignal }) =>
      getJson<T>(`/companies/${encodeURIComponent(ticker)}/${path}`, undefined, signal),
    staleTime: STALE,
  }
}

export function useAnalysts(ticker: string) {
  return useQuery(companyQuery<Analysts>(ticker, 'analysts'))
}

export function useOwnership(ticker: string) {
  return useQuery(companyQuery<Ownership>(ticker, 'ownership'))
}

export function useCompanyEvents(ticker: string) {
  return useQuery(companyQuery<CompanyEvents>(ticker, 'events'))
}

export function useCompanyNews(ticker: string, onlyMentions = false) {
  return useQuery({
    queryKey: ['news', ticker, onlyMentions],
    queryFn: ({ signal }) =>
      getJson<CompanyNews>(
        `/companies/${encodeURIComponent(ticker)}/news`,
        onlyMentions ? { only_mentions: 'true' } : undefined,
        signal,
      ),
    staleTime: STALE,
    placeholderData: keepPreviousData,
  })
}

// --- Dashboard de mercado (2.7) -----------------------------------------------------------

export function useMarket(range: MacroRange) {
  return useQuery({
    queryKey: ['market', range],
    queryFn: ({ signal }) => getJson<Market>('/market', { range }, signal),
    staleTime: STALE,
    placeholderData: keepPreviousData,
  })
}

// --- Marcadores de la gráfica (2.8) -------------------------------------------------------

export function useChartEvents(ticker: string, range: PriceRange, enabled: boolean) {
  return useQuery({
    queryKey: ['chart-events', ticker, range],
    queryFn: ({ signal }) =>
      getJson<ChartEvents>(
        `/companies/${encodeURIComponent(ticker)}/chart-events`,
        { range },
        signal,
      ),
    enabled,
    staleTime: STALE,
    placeholderData: keepPreviousData,
  })
}

// --- Portafolio (3.1) ---------------------------------------------------------------------

export function usePortfolio() {
  return useQuery({
    queryKey: ['portfolio', 'summary'],
    queryFn: ({ signal }) => getJson<Portfolio>('/portfolio', undefined, signal),
    staleTime: STALE,
  })
}

export function useTransactions() {
  return useQuery({
    queryKey: ['portfolio', 'transactions'],
    queryFn: ({ signal }) => getJson<Transaction[]>('/portfolio/transactions', undefined, signal),
    staleTime: STALE,
  })
}

/** `null` con el portafolio vacío. */
export function usePortfolioAnalysis() {
  return useQuery({
    queryKey: ['portfolio', 'analysis'],
    queryFn: ({ signal }) =>
      getJson<PortfolioAnalysis | null>('/portfolio/analysis', undefined, signal),
    staleTime: STALE,
  })
}

/** `null` con el portafolio vacío. */
export function usePortfolioDividends() {
  return useQuery({
    queryKey: ['portfolio', 'dividends'],
    queryFn: ({ signal }) =>
      getJson<PortfolioDividends | null>('/portfolio/dividends', undefined, signal),
    staleTime: STALE,
  })
}

/** Cualquier cambio en las transacciones mueve todas las vistas del portafolio. */
function usePortfolioMutation<V, R>(fn: (vars: V) => Promise<R>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => client.invalidateQueries({ queryKey: ['portfolio'] }),
  })
}

/** Crea una transacción, o corrige la de `id`. */
export function useSaveTransaction() {
  return usePortfolioMutation(({ id, ...body }: TransactionIn & { id?: number }) =>
    id === undefined
      ? sendJson<Transaction>('POST', '/portfolio/transactions', body)
      : sendJson<Transaction>('PUT', `/portfolio/transactions/${String(id)}`, body),
  )
}

export function useDeleteTransaction() {
  return usePortfolioMutation((id: number) =>
    sendJson<undefined>('DELETE', `/portfolio/transactions/${String(id)}`),
  )
}

/** Revisión del CSV (no guarda nada); `csv = null` no consulta. */
export function useImportPreview(csv: string | null) {
  return useQuery({
    queryKey: ['portfolio-import', csv],
    queryFn: () => sendJson<ImportResult>('POST', '/portfolio/import/preview', { csv }),
    enabled: csv !== null,
    staleTime: 0,
    gcTime: 0,
  })
}

export function useImportTransactions() {
  return usePortfolioMutation((csv: string) =>
    sendJson<ImportResult>('POST', '/portfolio/import', { csv }),
  )
}

// --- Alertas (3.2) -----------------------------------------------------------------------

export function useAlertRules() {
  return useQuery({
    queryKey: ['alerts', 'rules'],
    queryFn: ({ signal }) => getJson<AlertRules>('/alerts/rules', undefined, signal),
    staleTime: STALE,
  })
}

export function useAlertEvents(unreadOnly = false) {
  return useQuery({
    queryKey: ['alerts', 'events', unreadOnly],
    queryFn: ({ signal }) =>
      getJson<AlertEvents>('/alerts/events', { unread_only: unreadOnly || undefined }, signal),
    staleTime: STALE,
    placeholderData: keepPreviousData,
  })
}

/** Avisos sin leer, para el menú: los jobs pueden crear avisos mientras la app está abierta. */
export function useUnreadAlerts() {
  return useQuery({
    queryKey: ['alerts', 'unread'],
    queryFn: ({ signal }) => getJson<Unread>('/alerts/unread', undefined, signal),
    refetchInterval: 60_000,
  })
}

/** Reglas y avisos se mueven juntos (una regla nueva fija su estado; leer baja el contador). */
function useAlertsMutation<V, R>(fn: (vars: V) => Promise<R>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => client.invalidateQueries({ queryKey: ['alerts'] }),
  })
}

/** Crea una alerta, o cambia la condición de la de `id` (empieza de cero). */
export function useSaveAlertRule() {
  return useAlertsMutation(({ id, ...body }: AlertRuleIn & { id?: number }) =>
    id === undefined
      ? sendJson<AlertRule>('POST', '/alerts/rules', body)
      : sendJson<AlertRule>('PUT', `/alerts/rules/${String(id)}`, body),
  )
}

export function usePatchAlertRule() {
  return useAlertsMutation(({ id, ...body }: AlertRulePatch & { id: number }) =>
    sendJson<AlertRule>('PATCH', `/alerts/rules/${String(id)}`, body),
  )
}

export function useDeleteAlertRule() {
  return useAlertsMutation((id: number) =>
    sendJson<undefined>('DELETE', `/alerts/rules/${String(id)}`),
  )
}

/** Sin ids marca todos. */
export function useMarkAlertsRead() {
  return useAlertsMutation((ids?: number[]) =>
    sendJson<Unread>('POST', '/alerts/events/read', ids ? { ids } : {}),
  )
}

export function useTestTelegram() {
  return useMutation({
    mutationFn: () => sendJson<TelegramTest>('POST', '/alerts/telegram/test'),
  })
}

// --- Backtesting (3.3) -------------------------------------------------------------------

/** Corre un backtest; no se guarda en caché: cada corrida usa los datos de ese momento. */
export function useRunBacktest() {
  return useMutation({
    mutationFn: (body: BacktestIn) => sendJson<Backtest>('POST', '/backtests', body),
  })
}
