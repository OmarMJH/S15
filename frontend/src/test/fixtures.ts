import type {
  AlertEvents,
  AlertRule,
  AlertRules,
  Analysts,
  CompanyEvents,
  CompanyNews,
  CompareGroup,
  CompareMetric,
  CompareRow,
  CompanySummary,
  DataStatus,
  DcfOut,
  Financials,
  Glossary,
  Jobs,
  Market,
  Ownership,
  Peers,
  Performance,
  Portfolio,
  PortfolioAnalysis,
  PortfolioDividends,
  Position,
  PriceSeries,
  QuoteSettings,
  WatchlistIntraday,
  Ratios,
  Scores,
  ScreenerMeta,
  Transaction,
  Valuation,
  Watchlist,
  WatchlistItem,
} from '../api/client'

export const summary: CompanySummary = {
  ticker: 'DEMO',
  name: 'Demo Corp',
  type: 'stock',
  exchange: 'Nasdaq',
  cik: 1,
  sic: '3571',
  sic_description: 'Electronic Computers',
  industry: 'Tecnología',
  sector: 'Tecnología',
  filer_type: '10-K',
  fiscal_year_end: '0928',
  website: null,
  price: { last: 291.27, date: '2025-03-03', change: -7.73, change_pct: -0.0259, currency: 'USD' },
  range_52w: { high: 302.14, low: 189.54, pct_from_high: -0.036, pct_from_low: 0.537 },
  kpis: {
    market_cap: { value: 2_912_700_000_000, na_reason: null },
    enterprise_value: { value: 3_073_730_000_000, na_reason: null },
    pe: { value: 27.4, na_reason: null },
    ev_ebitda: { value: null, na_reason: 'EBITDA ≤ 0' },
    dividend_yield: { value: 0.003, na_reason: null },
    beta: { value: 1.1, na_reason: null },
    avg_volume_3m: { value: 43_100_000, na_reason: null },
  },
  signals: {
    rows: [
      {
        indicator: 'Precio vs SMA 200',
        value: 262.3,
        signal: 'alcista',
        note: 'precio sobre la SMA 200',
      },
      { indicator: 'RSI (14)', value: 54.5, signal: 'neutral', note: 'entre 30 y 70' },
    ],
    counts: { alcista: 1, bajista: 0, neutral: 1 },
  },
  fundamentals_available: true,
  fundamentals_note: null,
  sources: [{ dataset: 'prices', source: 'yfinance', as_of: '2026-11-23T07:20:00Z', detail: null }],
  warnings: [],
}

export const prices: PriceSeries = {
  ticker: 'DEMO',
  range: '1A',
  interval: 'D',
  adjusted: true,
  bars: [
    { date: '2025-02-28', open: 290, high: 300, low: 288, close: 299, volume: 1_000_000 },
    { date: '2025-03-03', open: 298, high: 299, low: 290, close: 291.27, volume: 900_000 },
  ],
  indicators: {},
  levels: [],
  fibonacci: null,
  signals: summary.signals,
  sources: summary.sources,
  warnings: [],
}

export const financials: Financials = {
  ticker: 'DEMO',
  period: 'annual',
  available: true,
  note: null,
  periods: [
    {
      label: 'FY2023',
      period_end: '2023-12-31',
      period_start: '2023-01-01',
      fiscal_year: 2023,
      fiscal_quarter: null,
      filed: '2024-02-01',
    },
    {
      label: 'FY2024',
      period_end: '2024-12-31',
      period_start: '2024-01-01',
      fiscal_year: 2024,
      fiscal_quarter: null,
      filed: '2025-02-01',
    },
  ],
  statements: [
    {
      key: 'income',
      label: 'Estado de resultados',
      rows: [
        {
          concept: 'revenue',
          label: 'Ingresos',
          format: 'currency',
          values: [380_000_000_000, 391_035_000_000],
          derived: [false, false],
        },
        {
          concept: 'gross_profit',
          label: 'Utilidad bruta',
          format: 'currency',
          values: [170_000_000_000, 180_683_000_000],
          derived: [false, true],
        },
      ],
    },
    { key: 'balance', label: 'Balance general', rows: [] },
    { key: 'cashflow', label: 'Flujo de efectivo', rows: [] },
  ],
  sources: [],
  warnings: [],
}

export const dataStatus: DataStatus = {
  providers: [
    {
      name: 'yfinance',
      configured: true,
      note: null,
      limit: 'sin límite publicado',
      calls_24h: 4,
      errors_24h: 0,
      last_call_at: '2026-11-23T07:20:00Z',
    },
    {
      name: 'sec_edgar',
      configured: false,
      note: 'falta SEC_USER_AGENT',
      limit: '10/s',
      calls_24h: 0,
      errors_24h: 0,
      last_call_at: null,
    },
  ],
  datasets: [
    {
      ticker: 'AAPL',
      dataset: 'prices',
      last_success_at: '2026-11-23T07:20:00Z',
      last_attempt_at: '2026-11-23T07:20:00Z',
      last_error: null,
      source: 'yfinance',
    },
  ],
  issues: [
    {
      id: 1,
      ticker: 'AAPL',
      dataset: 'prices',
      check: 'salto_sin_split',
      details: { count: 1 },
      detected_at: '2026-11-23T07:20:00Z',
    },
  ],
}

const entry = {
  aliases: [],
  formula: null,
  details: null,
  reading: null,
  na: [],
  keys: [],
  xbrl_tags: [],
  xbrl_sum_of: [],
}

export const glossary: Glossary = {
  sections: [
    {
      key: 'valoracion',
      label: 'Valoración',
      intro: 'Múltiplos al último cierre.',
      where: ['Resumen', 'Ratios'],
      entries: [
        {
          ...entry,
          id: 'pe',
          term: 'P/E (TTM)',
          aliases: ['PER', 'precio utilidad'],
          summary: 'Cuántos dólares se pagan por cada dólar de utilidad.',
          formula: 'Precio / EPS diluido TTM',
          na: ['EPS ≤ 0'],
          keys: ['pe'],
        },
        {
          ...entry,
          id: 'market-cap',
          term: 'Market cap',
          summary: 'Valor de mercado de todas las acciones.',
          formula: 'Precio × Acciones diluidas',
          keys: ['market_cap'],
        },
      ],
    },
    {
      key: 'income',
      label: 'Estado de resultados',
      intro: null,
      where: ['Financieros'],
      entries: [
        {
          ...entry,
          id: 'ingresos',
          term: 'Ingresos',
          summary: 'Ventas totales del periodo.',
          details: '`Revenues` va primero porque es el total.',
          keys: ['revenue'],
          xbrl_tags: ['Revenues', 'SalesRevenueNet'],
        },
      ],
    },
  ],
}

export const screenerMeta: ScreenerMeta = {
  groups: [
    {
      key: 'precio',
      label: 'Precio y rendimiento total',
      fields: [
        { key: 'price', label: 'Precio', format: 'per_share' },
        { key: 'change_1d', label: 'Cambio 1D', format: 'percent' },
        { key: 'return_1y', label: 'Rendimiento 1A', format: 'percent' },
      ],
    },
    {
      key: 'valoracion',
      label: 'Valoración',
      fields: [
        { key: 'market_cap', label: 'Market cap', format: 'currency' },
        { key: 'pe', label: 'P/E (TTM)', format: 'multiple' },
        { key: 'dividend_yield', label: 'Dividend yield', format: 'percent' },
      ],
    },
  ],
  flags: [{ key: 'above_sma200', label: 'Precio > SMA 200' }],
  presets: [
    {
      key: 'value',
      name: 'Value',
      description: 'P/E ≤ 15, P/B ≤ 2 y F-Score ≥ 7.',
      filters: [{ kind: 'range', field: 'pe', max: 15 }],
      columns: ['price', 'pe', 'dividend_yield'],
      sort: { field: 'pe', desc: false },
    },
    {
      key: 'momentum',
      name: 'Momentum',
      description: 'Precio sobre la SMA 200 y rendimiento positivo.',
      filters: [
        { kind: 'flag', field: 'above_sma200' },
        { kind: 'range', field: 'return_1y', min: 0 },
      ],
      columns: ['return_1y', 'change_1d'],
      sort: { field: 'return_1y', desc: true },
    },
  ],
}

const demoItem: WatchlistItem = {
  ticker: 'DEMO',
  name: 'Demo Corp',
  type: 'stock',
  exchange: 'Nasdaq',
  sector: 'Tecnología',
  industry: 'Electronic Computers',
  notes: 'vigilar margen',
  added_at: '2026-11-20T10:00:00Z',
  tags: [1],
  as_of: '2025-03-03',
  fundamentals_period_end: '2024-12-31',
  values: {
    price: 291.27,
    change_1d: -0.0259,
    return_1y: 0.184,
    market_cap: 2_912_700_000_000,
    pe: 27.4,
    dividend_yield: 0.003,
  },
  flags: { above_sma200: true },
  na: {},
  spark: [250, 260, 270, 291.27],
}

export const watchlist: Watchlist = {
  items: [
    demoItem,
    {
      ...demoItem,
      ticker: 'SPY',
      name: 'SPDR S&P 500 ETF',
      type: 'etf',
      sector: null,
      industry: null,
      notes: null,
      tags: [],
      values: { ...demoItem.values, price: 590.1, market_cap: null, pe: null },
      na: {
        market_cap: 'Los ETF no tienen estados financieros',
        pe: 'Los ETF no tienen estados financieros',
      },
    },
  ],
  tags: [
    { id: 1, name: 'dividendos', color: 1, count: 1 },
    { id: 2, name: 'en vigilancia', color: 2, count: 0 },
  ],
}

export const jobs: Jobs = {
  request: null,
  jobs: [
    {
      job: 'filings',
      label: 'Filings de la SEC',
      schedule: 'diario, 07:00 (Nueva York)',
      manual: true,
      last_run: {
        job: 'filings',
        label: 'Filings de la SEC',
        scheduled_for: '2026-11-27T12:00:00Z',
        started_at: '2026-11-27T12:00:30Z',
        finished_at: '2026-11-27T12:00:40Z',
        status: 'success',
        stats: { fresh: 0, unchanged: 1, updated: 1, skipped: 1, failed: 0 },
        error: null,
      },
    },
    {
      job: 'precios_macro',
      label: 'Precios y macro',
      schedule: 'días hábiles de NYSE, 18:30 (Nueva York)',
      manual: true,
      last_run: null,
    },
  ],
}

export const quoteSettings: QuoteSettings = {
  interval_minutes: 60,
  options: [15, 30, 60, 120, 0],
  default_minutes: 60,
  market_open: true,
  next_slot: '2025-03-04T17:00:00Z',
}

/** Martes 4-mar-2025: barras de 15 min de 9:30 a 10:45 (la última en curso). */
const tuesdaySlots = Array.from({ length: 26 }, (_, i) =>
  new Date(Date.parse('2025-03-04T14:30:00Z') + i * 15 * 60_000).toISOString().replace('.000', ''),
)

export const watchlistIntraday: WatchlistIntraday = {
  range: '1D',
  bar_minutes: 15,
  sessions: [{ day: '2025-03-04', open: '2025-03-04T14:30:00Z', close: '2025-03-04T21:00:00Z' }],
  slots: tuesdaySlots,
  series: [
    {
      ticker: 'DEMO',
      reference: 100,
      prices: [100.5, 101, 100, 99.5, 101, 102, ...Array<null>(20).fill(null)],
      last: 102,
      change: 0.02,
    },
    { ticker: 'SPY', reference: 500, prices: Array<null>(26).fill(null), last: null, change: null },
  ],
  base_day: '2025-03-03',
  updated_at: '2025-03-04T16:00:20Z',
  live: true,
}

export const ratios: Ratios = {
  ticker: 'DEMO',
  available: true,
  note: null,
  period_end: '2024-12-31',
  price_date: '2025-03-03',
  financial_company: false,
  groups: [
    {
      key: 'valoracion',
      label: 'Valoración',
      metrics: [
        {
          key: 'pe',
          label: 'P/E (TTM)',
          format: 'multiple',
          value: 27.4,
          na_reason: null,
          percentile: 80,
          history: [],
        },
      ],
    },
  ],
  sources: [],
  warnings: [],
}

export const scores: Scores = {
  ticker: 'DEMO',
  available: true,
  note: null,
  financial_company: false,
  piotroski: {
    fiscal_year: 2024,
    period_end: '2024-12-31',
    score: 7,
    evaluated: 8,
    na_reason: null,
    criteria: [
      {
        key: 'roa_positive',
        label: 'ROA > 0',
        group: 'rentabilidad',
        passed: true,
        current: 0.0726,
        previous: 0.065,
        format: 'percent',
        note: null,
      },
      {
        key: 'gross_margin_up',
        label: 'Margen bruto mayor',
        group: 'eficiencia',
        passed: null,
        current: null,
        previous: 0.4,
        format: 'percent',
        note: 'faltan datos',
      },
      {
        key: 'no_dilution',
        label: 'Sin emisión neta de acciones',
        group: 'apalancamiento',
        passed: false,
        current: 105_000_000,
        previous: 100_000_000,
        format: 'shares',
        note: null,
      },
    ],
    history: [
      { fiscal_year: 2023, period_end: '2023-12-31', value: 6, zone: null },
      { fiscal_year: 2024, period_end: '2024-12-31', value: 7, zone: null },
    ],
  },
  altman: {
    model: 'Z',
    label: 'Z original (manufactura)',
    value: 4.75,
    zone: 'segura',
    na_reason: null,
    period_end: '2024-12-31',
    price_date: '2025-03-03',
    safe_above: 2.99,
    distress_below: 1.81,
    components: [
      { key: 'x1', label: 'Capital de trabajo / activo total', weight: 1.2, value: 0.2 },
      { key: 'x2', label: 'Utilidades retenidas / activo total', weight: 1.4, value: null },
    ],
    history: [{ fiscal_year: 2024, period_end: '2024-12-31', value: 4.2, zone: 'segura' }],
  },
  beneish: {
    fiscal_year: 2024,
    period_end: '2024-12-31',
    value: -1.66,
    flagged: true,
    threshold: -1.78,
    na_reason: null,
    indices: [
      {
        key: 'dsri',
        label: 'Días de cobranza (DSRI)',
        weight: 0.92,
        value: 1.5,
        contribution: 1.38,
        neutral: false,
        note: null,
        typical: 1.031,
        manipulators: 1.465,
      },
      {
        key: 'sgai',
        label: 'Gasto de venta y administración (SGAI)',
        weight: -0.172,
        value: 1,
        contribution: -0.172,
        neutral: true,
        note: 'faltan datos',
        typical: 1.054,
        manipulators: 1.041,
      },
      {
        key: 'tata',
        label: 'Devengos / activo total (TATA)',
        weight: 4.679,
        value: -0.03,
        contribution: -0.14,
        neutral: false,
        note: null,
        typical: 0.018,
        manipulators: 0.031,
      },
    ],
    history: [
      { fiscal_year: 2023, period_end: '2023-12-31', value: -2.4, zone: null },
      { fiscal_year: 2024, period_end: '2024-12-31', value: -1.66, zone: null },
    ],
  },
  sources: [],
  warnings: [],
}

const dcfOut: DcfOut = {
  price: 100,
  fcf_base: 120_000_000,
  cost_of_equity: 0.09,
  wacc: 0.085,
  equity_weight: 0.9,
  per_share: { value: 125, na_reason: null },
  upside: 0.25,
  margin_of_safety: 0.2,
  enterprise_value: 1_400_000_000,
  equity_value: 1_250_000_000,
  terminal_value: 2_000_000_000,
  pv_terminal: 900_000_000,
  terminal_share: 0.64,
  projection: [
    { year: 1, growth: 0.1, fcf: 132_000_000, discount_factor: 0.9217, present_value: 121_660_000 },
    {
      year: 2,
      growth: 0.06,
      fcf: 139_920_000,
      discount_factor: 0.8495,
      present_value: 118_860_000,
    },
  ],
  sensitivity: {
    waccs: [0.075, 0.085, 0.095],
    growths: [0.02, 0.025, 0.03],
    values: [
      [130, 140, 150],
      [115, 125, 135],
      [100, 108, null],
    ],
  },
  implied_growth: { value: 0.052, na_reason: null },
  ddm: { value: 60, na_reason: null },
  ranges: [{ key: 'dcf', label: 'DCF', low: 108, high: 140 }],
}

export const valuation: Valuation = {
  ticker: 'DEMO',
  available: true,
  note: null,
  financial_company: false,
  price: 100,
  price_date: '2025-03-03',
  period_end: '2024-12-31',
  shares: 10_000_000,
  net_debt: 150_000_000,
  total_debt: 300_000_000,
  market_cap: 1_000_000_000,
  fcf_ttm: 120_000_000,
  fcf_avg3: null,
  defaults: {
    fcf_base_kind: 'ttm',
    growth_high: 0.1,
    years_high: 5,
    years_fade: 5,
    terminal_growth: 0.025,
    risk_free: 0.04,
    beta: 1.0,
    equity_risk_premium: 0.05,
    cost_of_debt: 0.05,
    tax_rate: 0.21,
    ddm_growth: 0.03,
    wacc_override: null,
  },
  notes: {
    risk_free: 'Sin la serie DGS10 de FRED (falta FRED_API_KEY): se usa 4.0 % como referencia.',
    growth_high: 'CAGR de ingresos de 5 años (10.0%), acotado a 0–15 %.',
  },
  dcf: dcfOut,
  multiples: [
    {
      key: 'pe',
      label: 'P/E',
      current: 20,
      mean_5y: 18,
      median_5y: 17.5,
      mean_10y: 16,
      median_10y: 15,
      points_10y: 40,
      implied_price: 75,
    },
  ],
  comparables: [
    {
      key: 'pe',
      label: 'P/E',
      current: 20,
      peers: 4,
      median: 18,
      p25: 15,
      p75: 22,
      implied_price: 90,
      implied_low: 75,
      implied_high: 110,
    },
  ],
  comparables_peers: ['OTRO', 'TERCERO', 'CUARTO', 'QUINTO'],
  comparables_note: null,
  graham: { value: { value: 80, na_reason: null }, eps: 5, bvps: 56.9 },
  ranges: [
    { key: 'graham', label: 'Graham', low: 80, high: 80 },
    { key: 'range_52w', label: 'Rango 52 semanas', low: 85, high: 120 },
  ],
  fcf_history: [
    { fiscal_year: 2023, period_end: '2023-12-31', value: 100_000_000 },
    { fiscal_year: 2024, period_end: '2024-12-31', value: 120_000_000 },
  ],
  sources: [],
  warnings: [],
}

export const recalculated: DcfOut = {
  ...dcfOut,
  per_share: { value: 150, na_reason: null },
  upside: 0.5,
}

// --- Pares y comparador (2.5) ------------------------------------------------------------

export const compareMetrics: CompareMetric[] = [
  {
    key: 'market_cap',
    label: 'Market cap',
    format: 'currency',
    group: 'contexto',
    higher_is_better: null,
  },
  {
    key: 'return_1y',
    label: 'Rendimiento 1A',
    format: 'percent',
    group: 'contexto',
    higher_is_better: true,
  },
  {
    key: 'pe',
    label: 'P/E (TTM)',
    format: 'multiple',
    group: 'valoracion',
    higher_is_better: false,
  },
  {
    key: 'ev_ebitda',
    label: 'EV/EBITDA',
    format: 'multiple',
    group: 'valoracion',
    higher_is_better: false,
  },
  {
    key: 'gross_margin',
    label: 'Margen bruto',
    format: 'percent',
    group: 'rentabilidad',
    higher_is_better: true,
  },
  {
    key: 'revenue_growth',
    label: 'Ingresos (YoY)',
    format: 'percent',
    group: 'crecimiento',
    higher_is_better: true,
  },
  {
    key: 'debt_to_equity',
    label: 'Deuda / Capital',
    format: 'ratio',
    group: 'salud',
    higher_is_better: false,
  },
]

export const compareGroups: CompareGroup[] = [
  { key: 'contexto', label: 'Tamaño, rendimiento y riesgo', scored: false },
  { key: 'valoracion', label: 'Valoración', scored: true },
  { key: 'rentabilidad', label: 'Rentabilidad', scored: true },
  { key: 'crecimiento', label: 'Crecimiento', scored: true },
  { key: 'salud', label: 'Salud financiera', scored: true },
]

export function compareRow(
  ticker: string,
  values: Record<string, number | null>,
  percentiles: Record<string, number | null> = {},
  scores: Record<string, number | null> = {},
): CompareRow {
  return {
    ticker,
    name: `${ticker} Inc`,
    type: 'stock',
    sector: 'Tecnología',
    industry: 'Semiconductores',
    as_of: '2025-03-03',
    values,
    na: { pe: 'EPS ≤ 0' },
    percentiles,
    scores,
  }
}

export const peers: Peers = {
  ticker: 'DEMO',
  sector: 'Tecnología',
  industry: 'Semiconductores',
  sector_etf: 'XLK',
  source: 'proveedor',
  peers: ['OTRO', 'TERCERO', 'NOEXISTE'],
  metrics: compareMetrics,
  groups: compareGroups,
  company: compareRow(
    'DEMO',
    {
      market_cap: 3e12,
      return_1y: 0.2,
      pe: 30,
      ev_ebitda: 22,
      gross_margin: 0.45,
      revenue_growth: 0.1,
      debt_to_equity: 1.5,
    },
    {
      return_1y: 100,
      pe: 0,
      ev_ebitda: 0,
      gross_margin: 100,
      revenue_growth: 100,
      debt_to_equity: 0,
    },
    { valoracion: 0, rentabilidad: 100, crecimiento: 100, salud: 0 },
  ),
  rows: [
    compareRow(
      'OTRO',
      {
        market_cap: 1e11,
        return_1y: -0.1,
        pe: null,
        ev_ebitda: 12,
        gross_margin: 0.3,
        revenue_growth: 0.02,
        debt_to_equity: 0.4,
      },
      {
        return_1y: 0,
        pe: null,
        ev_ebitda: 100,
        gross_margin: 0,
        revenue_growth: 0,
        debt_to_equity: 100,
      },
    ),
  ],
  median: {
    market_cap: 1e11,
    return_1y: -0.1,
    pe: null,
    ev_ebitda: 12,
    gross_margin: 0.3,
    revenue_growth: 0.02,
    debt_to_equity: 0.4,
  },
  pending: ['TERCERO', 'NOEXISTE'],
  warnings: [],
}

export const performance: Performance = {
  range: '1A',
  dates: ['2025-03-03', '2025-03-04'],
  series: [
    { ticker: 'DEMO', values: [100, 101] },
    { ticker: 'XLK', values: [100, 100.5] },
    { ticker: 'OTRO', values: [100, 99] },
  ],
  missing: [],
}

// --- Analistas, insiders y eventos (2.6) ---------------------------------------------------

export const analysts: Analysts = {
  ticker: 'DEMO',
  available: true,
  note: null,
  price: 100,
  recommendations: [
    { period: '2025-02-01', strong_buy: 5, buy: 10, hold: 8, sell: 1, strong_sell: 0 },
    { period: '2025-03-01', strong_buy: 6, buy: 11, hold: 7, sell: 1, strong_sell: 0 },
  ],
  price_target: {
    as_of: '2025-03-03',
    low: 90,
    mean: 120,
    median: 118,
    high: 150,
    analysts: 20,
    upside_mean: 0.2,
  },
  surprises: [
    {
      period_end: '2024-12-31',
      fiscal_year: 2024,
      fiscal_quarter: 4,
      report_date: '2025-02-01',
      eps_actual: 1.2,
      eps_estimate: 1.25,
      surprise_pct: -0.04,
    },
  ],
  estimates_as_of: '2025-03-03',
  estimates: [
    {
      period: '0q',
      label: 'Trimestre actual',
      eps_avg: 1.3,
      eps_low: 1.2,
      eps_high: 1.4,
      eps_year_ago: 1.1,
      eps_growth: 0.18,
      eps_analysts: 15,
      revenue_avg: 2.3e9,
      revenue_low: null,
      revenue_high: null,
      revenue_growth: null,
      revenue_analysts: null,
      trend: { current: 1.3, '90d': 1.2 },
      revisions: { up_30d: 4, down_30d: 1 },
    },
  ],
  sources: [],
  warnings: [],
}

export const ownership: Ownership = {
  ticker: 'DEMO',
  available: true,
  note: null,
  insiders: [
    {
      filing_date: '2025-02-20',
      transaction_date: '2025-02-18',
      name: 'Pérez Ana',
      title: 'Chief Financial Officer',
      code: 'S',
      code_label: 'Venta en mercado',
      shares: -1000,
      price: 150,
      value: 150_000,
      shares_after: 9000,
      derivative: false,
    },
    {
      filing_date: '2025-01-05',
      transaction_date: '2025-01-03',
      name: 'Pérez Ana',
      title: 'Chief Financial Officer',
      code: 'M',
      code_label: 'Ejercicio de opciones',
      shares: 2000,
      price: 20,
      value: 40_000,
      shares_after: 10000,
      derivative: true,
    },
  ],
  insider_months: [
    { month: '2025-01-01', bought: 0, sold: 0, net: 0 },
    { month: '2025-02-01', bought: 0, sold: 150_000, net: -150_000 },
  ],
  summary: {
    as_of: '2025-03-03',
    insiders_pct: 0.02,
    institutions_pct: 0.65,
    institutions_float_pct: 0.66,
    institutions_count: 1500,
  },
  holders: [
    {
      holder: 'Vanguard',
      report_date: '2024-12-31',
      shares: 8e6,
      value: 9e8,
      pct_outstanding: 0.08,
      change: 0.01,
    },
  ],
  short_interest: [
    { settlement_date: '2025-01-15', short_shares: 1.5e6, pct_float: null, days_to_cover: null },
    { settlement_date: '2025-02-14', short_shares: 2e6, pct_float: 0.021, days_to_cover: 1.8 },
  ],
  sources: [],
  warnings: [],
}

export const companyEvents: CompanyEvents = {
  ticker: 'DEMO',
  upcoming: [
    {
      date: '2025-04-30',
      type: 'earnings',
      label: 'Reporte de resultados',
      detail: 'T1 2025 · antes de la apertura · EPS estimado $1.30',
    },
  ],
  recent: [{ date: '2025-02-01', type: 'earnings', label: 'Reporte de resultados', detail: null }],
  dividends_by_year: [
    { year: 2023, dps: 0.9, payments: 4, growth: null, partial: false },
    { year: 2024, dps: 1.0, payments: 4, growth: 0.111, partial: false },
  ],
  sources: [],
  warnings: [],
}

const sentimentDay = (date: string, positive: number, neutral: number, negative: number) => {
  const count = positive + neutral + negative
  return {
    date,
    count,
    positive,
    neutral,
    negative,
    average: count ? (positive * 0.9 - negative * 0.8) / count : null,
  }
}

export const companyNews: CompanyNews = {
  ticker: 'DEMO',
  items: [
    {
      published_at: '2025-03-01T14:00:00Z',
      headline: 'Demo sube <b>fuerte</b>',
      summary: 'Resumen',
      publisher: 'Reuters',
      url: 'https://example.com/n/1',
      sentiment: 'positiva',
      sentiment_score: 0.92,
      mentions: true,
    },
    {
      published_at: '2025-02-28T10:00:00Z',
      headline: 'El petróleo cae',
      summary: null,
      publisher: 'Yahoo',
      url: 'https://example.com/n/2',
      sentiment: 'negativa',
      sentiment_score: -0.81,
      mentions: false,
    },
  ],
  sentiment: {
    model: 'DistilRoBERTa de noticias financieras',
    note: null,
    names: ['DEMO'],
    min_news: 3,
    total: 2,
    mentioning: 1,
    unscored: 0,
    week: { days: 7, count: 4, positive: 2, neutral: 1, negative: 1, average: 0.25 },
    month: { days: 30, count: 2, positive: 1, neutral: 1, negative: 0, average: null },
    daily: [
      sentimentDay('2025-02-28', 0, 1, 0),
      sentimentDay('2025-03-01', 1, 0, 0),
      sentimentDay('2025-03-02', 0, 0, 0),
    ],
  },
  sources: [],
  warnings: [],
}

// --- Dashboard de mercado (2.7) -----------------------------------------------------------

const returns = (base: number) => ({
  '1D': base / 10,
  '1S': base / 5,
  '1M': base,
  '3M': base * 2,
  YTD: base * 3,
  '1A': base * 4,
})

export const market: Market = {
  as_of: '2025-03-03',
  indices: [
    {
      symbol: 'SPY',
      name: 'S&P 500',
      price: 580,
      as_of: '2025-03-03',
      returns: returns(0.01),
      spark: [1, 2, 3],
    },
  ],
  sectors: [
    {
      symbol: 'XLK',
      name: 'Tecnología',
      sector: 'Tecnología',
      price: 230,
      as_of: '2025-03-03',
      returns: returns(0.02),
      spark: [],
    },
    {
      symbol: 'XLE',
      name: 'Energía',
      sector: 'Energía',
      price: 90,
      as_of: '2025-03-03',
      returns: returns(-0.03),
      spark: [],
    },
  ],
  macro: [
    {
      series_id: 'T10Y2Y',
      label: 'Pendiente 10A − 2A',
      group: 'tasas',
      unit: 'percent',
      note: 'Debajo de 0 la curva está invertida.',
      last: { date: '2025-03-03', value: 0.25 },
      previous: { date: '2025-02-03', value: 0.1 },
      year_ago: { date: '2024-03-01', value: -0.4 },
      history: [
        { date: '2025-02-03', value: 0.1 },
        { date: '2025-03-03', value: 0.25 },
      ],
    },
    {
      series_id: 'VIXCLS',
      label: 'VIX (volatilidad esperada)',
      group: 'riesgo',
      unit: 'index',
      note: null,
      last: { date: '2025-03-03', value: 22 },
      previous: { date: '2025-02-03', value: 20 },
      year_ago: null,
      history: [{ date: '2025-03-03', value: 22 }],
    },
  ],
  macro_range: '5A',
  yield_curve: {
    as_of: '2025-03-03',
    year_ago_date: '2024-03-03',
    today: [{ label: '10A', years: 10, value: 4.2 }],
    year_ago: [{ label: '10A', years: 10, value: 4.3 }],
  },
  gainers: [{ ticker: 'DEMO', name: 'Demo Corp', price: 101, change_1d: 0.021 }],
  losers: [],
  events: [
    {
      ticker: 'DEMO',
      date: '2025-04-30',
      type: 'earnings',
      label: 'Reporte de resultados',
      detail: 'T1 2025',
    },
  ],
  pending_symbols: ['QQQ'],
  pending_series: ['DGS2'],
  warnings: [],
}

// --- Portafolio ---------------------------------------------------------------------------

const position: Position = {
  ticker: 'DEMO',
  name: 'Demo Corp',
  type: 'stock',
  sector: 'Tecnología',
  quantity: 60,
  avg_cost: 90.2,
  cost: 5412,
  price: 150,
  price_date: '2025-03-03',
  change_1d: 0.012,
  value: 9000,
  weight: 0.75,
  unrealized: 3588,
  unrealized_pct: 0.663,
  realized: 1192,
  dividends: 25.5,
  total: 4805.5,
  opened: '2024-05-01',
}

export const portfolio: Portfolio = {
  as_of: '2025-03-03',
  since: '2024-01-02',
  transactions: 3,
  totals: {
    value: 12000,
    market_value: 9000,
    cash: 3000,
    cost: 5412,
    unrealized: 3588,
    unrealized_pct: 0.663,
    realized: 1092,
    dividends: 25.5,
    gain: 4705.5,
    deposits: 5000,
    implicit: 2294.5,
    withdrawals: 0,
    net_contributed: 7294.5,
    day_change: 106.7,
    day_change_pct: 0.009,
    twr: { value: 0.482 },
    twr_annualized: { value: 0.401 },
    xirr: { value: null, na_reason: 'menos de un año de historia' },
  },
  positions: [position],
  closed: [
    {
      ...position,
      ticker: 'OTRO',
      name: 'Otro Inc',
      quantity: 0,
      avg_cost: null,
      cost: 0,
      value: 0,
      weight: null,
      unrealized: 0,
      unrealized_pct: null,
      realized: -100,
      dividends: 0,
      total: -100,
      opened: null,
    },
  ],
  warnings: ['Las compras superaron el efectivo registrado por $2,294.50.'],
}

export const transactions: Transaction[] = [
  {
    id: 3,
    type: 'sell',
    date: '2024-07-01',
    ticker: 'DEMO',
    name: 'Demo Corp',
    quantity: 40,
    price: 120,
    fees: 0,
    amount: null,
    cash: 4800,
    split_factor: 1,
    realized: 1192,
    notes: null,
    warning: null,
  },
  {
    id: 2,
    type: 'buy',
    date: '2024-05-01',
    ticker: 'DEMO',
    name: 'Demo Corp',
    quantity: 10,
    price: 900.5,
    fees: 1.5,
    amount: null,
    cash: -9006.5,
    split_factor: 10,
    realized: null,
    notes: 'con coma, y más',
    warning: 'El precio no está en el rango de ese día ($850.00 a $870.00)',
  },
  {
    id: 1,
    type: 'deposit',
    date: '2024-01-02',
    ticker: null,
    name: null,
    quantity: null,
    price: null,
    fees: 0,
    amount: 5000,
    cash: 5000,
    split_factor: 1,
    realized: null,
    notes: null,
    warning: null,
  },
]

const metric = (value: number) => ({ value })
const riskMetrics = {
  return: metric(0.12),
  volatility: metric(0.18),
  sharpe: metric(0.5),
  sortino: metric(0.8),
  beta: metric(1.05),
  alpha: metric(0.02),
  max_drawdown: metric(-0.15),
  var_95: metric(-0.016),
  cvar_95: metric(-0.022),
  correlation: metric(0.83),
}

export const portfolioAnalysis: PortfolioAnalysis = {
  benchmark: 'SPY',
  as_of: '2025-03-03',
  periods: {
    portfolio: { '1A': 0.21, '3A': null, START: 0.482 },
    benchmark: { '1A': 0.18, '3A': null, START: 0.35 },
  },
  series: {
    dates: ['2024-01-01', '2024-06-03', '2025-03-03'],
    portfolio: [100, 120, 148.2],
    benchmark: [100, 110, 135],
    value: [null, 8000, 12000],
    contributed: [null, 7294.5, 7294.5],
  },
  sectors: [
    { label: 'Tecnología', kind: 'sector', value: 9000, weight: 0.75, tickers: ['DEMO', 'ABC'] },
    { label: 'Efectivo', kind: 'cash', value: 3000, weight: 0.25, tickers: [] },
  ],
  positions: [
    {
      label: 'DEMO',
      kind: 'position',
      name: 'Demo Corp',
      value: 9000,
      weight: 0.75,
      tickers: ['DEMO'],
    },
    { label: 'Efectivo', kind: 'cash', value: 3000, weight: 0.25, tickers: [] },
  ],
  risk: {
    history: {
      since: '2024-12-02',
      sessions: 60,
      metrics: {
        ...riskMetrics,
        alpha: { value: null, na_reason: 'menos de un año de historia' },
      },
    },
    current: { since: '2024-03-04', sessions: 252, metrics: riskMetrics },
    benchmark: { since: '2024-03-04', sessions: 252, metrics: riskMetrics },
    short_history: ['ABC'],
    risk_free_note: null,
  },
  correlations: {
    tickers: ['DEMO', 'ABC'],
    matrix: [
      [1, 0.42],
      [0.42, 1],
    ],
  },
}

export const portfolioDividends: PortfolioDividends = {
  as_of: '2025-03-03',
  received: 8.25,
  last_12m: 8.25,
  projected_12m: 60,
  yield_current: 0.0067,
  yield_on_cost: 0.011,
  months: [
    { month: '2024-11', amount: 6 },
    { month: '2024-12', amount: 0 },
    { month: '2025-01', amount: 0 },
    { month: '2025-02', amount: 2.25 },
  ],
  tickers: [
    {
      ticker: 'DEMO',
      name: 'Demo Corp',
      quantity: 60,
      dps_ttm: 1,
      projected: 60,
      yield_current: 0.0067,
      yield_on_cost: 0.011,
      last_12m: 8.25,
      received: 8.25,
    },
  ],
  upcoming: [
    { ticker: 'DEMO', name: 'Demo Corp', date: '2025-05-05', per_share: 0.3, estimated: 18 },
  ],
  rows: [
    {
      ticker: 'DEMO',
      name: 'Demo Corp',
      date: '2025-02-03',
      shares: 10,
      per_share: 0.25,
      calculated: 2.5,
      amount: 2.25,
      transaction_id: 9,
    },
    {
      ticker: 'DEMO',
      name: 'Demo Corp',
      date: '2024-11-04',
      shares: 24,
      per_share: 0.25,
      calculated: 6,
      amount: 6,
      transaction_id: null,
    },
  ],
}

// --- Alertas (3.2) -----------------------------------------------------------------------

const priceRule: AlertRule = {
  id: 1,
  kind: 'price',
  scope: 'ticker',
  ticker: 'DEMO',
  name: 'Demo Corp',
  direction: 'above',
  level: 250,
  level_adjusted: 62.5,
  threshold: null,
  score: null,
  days: null,
  active: true,
  note: 'tomar ganancias',
  description: 'Cierra arriba de $250.00',
  scope_label: 'DEMO',
  created_at: '2026-12-01T18:00:00Z',
  events: 2,
  last_event: '2026-12-03',
  states: [
    {
      ticker: 'DEMO',
      as_of: '2026-12-04',
      met: true,
      summary: 'Cierre de $63.10 el 4 dic 2026',
    },
  ],
}

export const alertRules: AlertRules = {
  telegram: { configured: false },
  rules: [
    priceRule,
    {
      ...priceRule,
      id: 2,
      kind: 'rsi',
      scope: 'watchlist',
      ticker: null,
      name: null,
      direction: 'below',
      level: null,
      level_adjusted: null,
      threshold: 30,
      note: null,
      description: 'RSI 14 abajo de 30',
      scope_label: 'Lista de interés',
      events: 0,
      last_event: null,
      states: [
        { ticker: 'OTRO', as_of: '2026-12-04', met: true, summary: 'RSI 14 de 27.4' },
        { ticker: 'DEMO', as_of: '2026-12-04', met: false, summary: 'RSI 14 de 55.0' },
      ],
    },
    {
      ...priceRule,
      id: 3,
      kind: 'score',
      scope: 'tracked',
      ticker: null,
      name: null,
      direction: null,
      level: null,
      level_adjusted: null,
      score: 'piotroski',
      active: false,
      note: null,
      description: 'Cambia el F-Score de Piotroski',
      scope_label: 'Lista y portafolio',
      events: 0,
      last_event: null,
      states: [],
    },
  ],
}

export const alertEvents: AlertEvents = {
  unread: 1,
  total: 2,
  items: [
    {
      id: 11,
      rule_id: 1,
      ticker: 'DEMO',
      date: '2026-12-03',
      kind: 'price',
      message: 'DEMO cerró en $251.30, arriba de $250.00',
      note: 'tomar ganancias',
      created_at: '2026-12-03T23:40:00Z',
      read: false,
      notified: true,
    },
    {
      id: 10,
      rule_id: null,
      ticker: 'OTRO',
      date: '2026-11-28',
      kind: 'earnings',
      message: 'OTRO reporta resultados mañana (antes de la apertura)',
      note: null,
      created_at: '2026-11-27T11:00:00Z',
      read: true,
      notified: false,
    },
  ],
}
