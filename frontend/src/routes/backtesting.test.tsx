import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { Backtest, BacktestLine } from '../api/client'
import { glossary, screenerMeta, watchlist } from '../test/fixtures'
import { mockFetchJson, renderRoute } from '../test/utils'

vi.mock('../components/charts/EChart', () => ({
  EChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}))

const base = {
  '/api/health': { body: { status: 'ok', database: 'ok', version: '0.1.0' } },
  '/api/glossary': { body: glossary },
  '/api/alerts/unread': { body: { unread: 0 } },
  '/api/screener/meta': { body: screenerMeta },
  '/api/screens': {
    body: [
      {
        id: 3,
        name: 'Baratas',
        filters: [{ kind: 'range', field: 'pe', min: 0, max: 12 }],
        columns: ['pe'],
        sort: { field: 'pe', desc: false },
      },
    ],
  },
  '/api/watchlist': { body: watchlist },
}

const DATES = ['2024-01-02', '2024-01-03', '2024-01-04']

function line(key: BacktestLine['key'], label: string, final: number, cagr: number): BacktestLine {
  return {
    key,
    label,
    values: [10_000, (10_000 + final) / 2, final],
    final_value: final,
    total_return: final / 10_000 - 1,
    cagr,
    volatility: 0.2,
    sharpe: 1.1,
    max_drawdown: -0.25,
    max_drawdown_peak: '2024-01-02',
    max_drawdown_trough: '2024-01-03',
  }
}

const smaResult: Backtest = {
  kind: 'sma_cross',
  title: 'Cruce de la SMA 50 y la SMA 200 en NVDA',
  start: '2016-12-05',
  end: '2026-12-04',
  capital: 10_000,
  cost_pct: 0.1,
  dates: DATES,
  lines: [
    line('strategy', 'Cruce 50/200', 702_300, 0.5301),
    line('buy_hold', 'Comprar y mantener NVDA', 610_000, 0.5095),
    line('benchmark', 'SPY', 38_500, 0.1444),
  ],
  drawdown: [0, -0.1, -0.05],
  stats: {
    trades: 2,
    closed: 1,
    win_rate: 1,
    average: 0.42,
    best: 0.42,
    worst: 0.42,
    exposure: 0.8,
    average_invested: 0.79,
    costs: 812.5,
  },
  trades: [
    {
      ticker: 'NVDA',
      entry_date: '2017-01-03',
      entry_price: 2.5,
      exit_date: '2018-11-01',
      exit_price: 3.55,
      sessions: 460,
      return: 0.42,
    },
    {
      ticker: 'NVDA',
      entry_date: '2019-06-03',
      entry_price: 4.1,
      exit_date: null,
      exit_price: 180.2,
      sessions: 1880,
      return: 42.95,
    },
  ],
  rebalances: [],
  warnings: ['La SMA 200 necesita 200 sesiones de historia.'],
  pit_computed: 0,
}

afterEach(() => {
  vi.restoreAllMocks()
})

function sent(fetchMock: ReturnType<typeof mockFetchJson>): unknown[] {
  return fetchMock.mock.calls
    .filter(([url, init]) => url === '/api/backtests' && init?.method === 'POST')
    .map(([, init]) => JSON.parse(init?.body as string) as unknown)
}

describe('backtesting', () => {
  it('corre un cruce de medias y compara contra comprar y mantener y SPY', async () => {
    const fetchMock = mockFetchJson({ ...base, 'POST /api/backtests': { body: smaResult } })
    renderRoute('/backtesting?ticker=nvda')

    const nav = screen.getByRole('navigation', { name: 'Principal' })
    expect(within(nav).getByRole('link', { name: 'Backtesting' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    const form = screen.getByRole('form', { name: 'Estrategia' })
    expect(within(form).getByLabelText('Ticker')).toHaveValue('NVDA')
    await userEvent.clear(within(form).getByLabelText('SMA rápida (sesiones)'))
    await userEvent.type(within(form).getByLabelText('SMA rápida (sesiones)'), '20')
    await userEvent.click(within(form).getByRole('button', { name: 'Correr backtest' }))

    await screen.findByRole('heading', { name: smaResult.title })
    expect(sent(fetchMock)).toEqual([
      expect.objectContaining({
        kind: 'sma_cross',
        ticker: 'NVDA',
        fast: 20,
        slow: 200,
        capital: 10_000,
        cost_pct: 0.1,
      }),
    ])
    const table = screen.getByRole('table', { name: 'Resultados del backtest comparados' })
    const headers = within(table)
      .getAllByRole('columnheader')
      .map((h) => h.textContent)
    expect(headers).toEqual(['Cruce 50/200', 'Comprar y mantener NVDA', 'SPY'])
    const cagr = within(table).getByRole('row', { name: /CAGR/ })
    expect(
      within(cagr)
        .getAllByRole('cell')
        .map((c) => c.textContent),
    ).toEqual(['53.0\u00a0%', '50.9\u00a0%', '14.4\u00a0%'])
    expect(within(cagr).getAllByRole('cell')[0]).toHaveClass('font-semibold')
    const final = within(table).getByRole('row', { name: /Valor final/ })
    expect(within(final).getAllByRole('cell')[0]).toHaveAttribute('title', '$702,300')
    expect(screen.getByText('La SMA 200 necesita 200 sesiones de historia.')).toBeInTheDocument()

    const trades = screen.getByRole('table', { name: 'Operaciones, la más reciente primero' })
    const [, open, closed] = within(trades).getAllByRole('row')
    expect(within(open).getByText('abierta')).toBeInTheDocument()
    expect(within(closed).getByText('▲ +42.0 %')).toBeInTheDocument()
    expect(screen.getByText('2 (1)')).toBeInTheDocument()
    expect(
      screen.getByRole('img', { name: /Valor de Cruce 50\/200, Comprar y mantener NVDA, SPY/ }),
    ).toBeInTheDocument()
  })

  it('prueba un filtro guardado sobre tickers escritos y muestra los rebalanceos', async () => {
    const screenResult: Backtest = {
      ...smaResult,
      kind: 'screen',
      title: 'Baratas: rebalanceo trimestral, los 2 primeros, en partes iguales',
      lines: [
        line('strategy', 'Baratas', 21_000, 0.08),
        line('universe', 'Universo igual ponderado', 23_000, 0.09),
        line('benchmark', 'SPY', 25_000, 0.1),
      ],
      rebalances: [
        { signal: '2024-01-02', executed: '2024-01-03', evaluated: 3, passed: 0, picks: [] },
        {
          signal: '2024-03-28',
          executed: '2024-04-01',
          evaluated: 3,
          passed: 2,
          picks: [
            { ticker: 'JPM', value: 11.2, filed: '2024-02-20' },
            { ticker: 'XOM', value: 11.9, filed: '2024-02-28' },
          ],
        },
      ],
      warnings: [],
      pit_computed: 140,
    }
    const fetchMock = mockFetchJson({ ...base, 'POST /api/backtests': { body: screenResult } })
    renderRoute('/backtesting')

    const form = screen.getByRole('form', { name: 'Estrategia' })
    await userEvent.click(within(form).getByRole('radio', { name: 'Screener' }))
    await userEvent.click(within(form).getByRole('button', { name: 'Correr backtest' }))
    expect(within(form).getByRole('alert')).toHaveTextContent('Elige un preset o un filtro')

    expect(await within(form).findByText('2 tickers de hoy.')).toBeInTheDocument()
    await userEvent.click(within(form).getByRole('radio', { name: 'Tickers que escribo' }))
    await userEvent.type(within(form).getByLabelText(/^Tickers/), 'jpm xom, ko')
    await within(form).findByRole('option', { name: 'Baratas' })
    await userEvent.selectOptions(within(form).getByLabelText('Filtros'), 'saved:3')
    const chips = within(form).getByRole('group', { name: 'Filtros activos' })
    expect(chips).toHaveTextContent('P/E (TTM) entre 0.0x y 12.0x')
    expect(within(form).getByLabelText('Ordenar por')).toHaveValue('pe')
    await userEvent.type(within(form).getByLabelText('Quedarse con los N primeros'), '2')
    await userEvent.click(within(form).getByRole('button', { name: 'Correr backtest' }))

    await screen.findByRole('heading', { name: screenResult.title })
    expect(sent(fetchMock)).toEqual([
      expect.objectContaining({
        kind: 'screen',
        universe: 'tickers',
        tickers: ['JPM', 'XOM', 'KO'],
        filters: [{ kind: 'range', field: 'pe', min: 0, max: 12 }],
        sort: { field: 'pe', desc: false },
        max_positions: 2,
        frequency: 'quarter',
        label: 'Baratas',
      }),
    ])
    expect(screen.getByText(/se calcularon 140 estados point-in-time nuevos/)).toBeInTheDocument()
    const list = screen.getByRole('list', { name: 'Rebalanceos, el más reciente primero' })
    const [latest, first] = within(list).getAllByRole('listitem')
    expect(latest).toHaveTextContent('2 de 3 pasan')
    expect(within(latest).getByText('JPM')).toHaveAttribute(
      'title',
      'Fundamentales del filing presentado el 20 feb 2024',
    )
    expect(latest).toHaveTextContent('JPM · 11.2x')
    expect(first).toHaveTextContent('En efectivo')
  })

  it('muestra el error de la API', async () => {
    mockFetchJson({
      ...base,
      'POST /api/backtests': { status: 404, body: { detail: 'No se encontró el ticker ZZZZ' } },
    })
    renderRoute('/backtesting?ticker=ZZZZ')

    await userEvent.click(screen.getByRole('button', { name: 'Correr backtest' }))

    await waitFor(() => {
      expect(screen.getAllByRole('alert').at(-1)).toHaveTextContent(
        'No se pudo correr el backtest. No se encontró el ticker ZZZZ',
      )
    })
  })
})
