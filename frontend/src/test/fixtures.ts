import type { CompanySummary, DataStatus, Financials, Glossary, PriceSeries } from '../api/client'

export const summary: CompanySummary = {
  ticker: 'DEMO',
  name: 'Demo Corp',
  type: 'stock',
  exchange: 'Nasdaq',
  cik: 1,
  sic: '3571',
  sic_description: 'Electronic Computers',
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
