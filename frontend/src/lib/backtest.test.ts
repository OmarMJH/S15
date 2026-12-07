import { describe, expect, it } from 'vitest'

import type { BacktestLine } from '../api/client'
import { bestLine, buildRequest, initialForm, parseTickers, type BacktestForm } from './backtest'

const TODAY = new Date(2026, 11, 6, 21, 30) // de noche: en UTC ya es el 7

function form(patch: Partial<BacktestForm> = {}): BacktestForm {
  return { ...initialForm('nvda', TODAY), ...patch }
}

describe('formulario de backtesting', () => {
  it('arranca con 10 años, $10,000 y 0.1 %', () => {
    expect(form()).toMatchObject({
      ticker: 'NVDA',
      start: '2016-12-06',
      end: '2026-12-06',
      capital: '10,000',
      cost: '0.1',
    })
  })

  it('arma el cruce de medias', () => {
    expect(buildRequest(form({ fast: '20', slow: '100', capital: '$25,000', cost: '' }))).toEqual({
      body: {
        kind: 'sma_cross',
        ticker: 'NVDA',
        fast: 20,
        slow: 100,
        start: '2016-12-06',
        end: '2026-12-06',
        capital: 25_000,
        cost_pct: 0,
      },
    })
  })

  it('arma el screener con tickers escritos', () => {
    const built = buildRequest(
      form({
        strategy: 'screen',
        universe: 'tickers',
        tickers: 'aapl, msft msft;jpm',
        filters: [{ kind: 'flag', field: 'above_sma200' }],
        sort: { field: 'return_1y', desc: true },
        top: '2',
        frequency: 'month',
        label: 'Momentum',
        start: '',
      }),
    )
    expect(built).toEqual({
      body: expect.objectContaining({
        kind: 'screen',
        universe: 'tickers',
        tickers: ['AAPL', 'MSFT', 'JPM'],
        max_positions: 2,
        frequency: 'month',
        label: 'Momentum',
        start: null,
        cost_pct: 0.1,
      }) as unknown,
    })
  })

  it.each([
    [{ capital: '0' }, 'El capital tiene que ser mayor que 0.'],
    [{ cost: '0,1' }, 'El costo es un porcentaje: 0.1, 0.25…'],
    [{ cost: '7' }, 'El costo por operación es de 5 % como máximo.'],
    [{ start: '2026-01-02', end: '2025-01-02' }, 'El inicio tiene que ser anterior al fin.'],
    [{ ticker: ' ' }, 'Escribe el ticker.'],
    [
      { fast: '200', slow: '50' },
      'La SMA rápida tiene que ser más corta que la lenta (entre 2 y 400).',
    ],
    [{ fast: '5.5' }, 'Las SMA son números de sesiones.'],
    [
      { strategy: 'screen' as const },
      'Elige un preset o un filtro guardado: sin filtros es el universo completo.',
    ],
    [
      { strategy: 'screen' as const, filters: [{ kind: 'flag' as const, field: 'x' }], top: '3' },
      'Para quedarse con los N primeros hace falta un orden.',
    ],
    [
      {
        strategy: 'screen' as const,
        filters: [{ kind: 'flag' as const, field: 'x' }],
        universe: 'tickers' as const,
        tickers: Array.from({ length: 41 }, (_, i) => `T${String(i)}`).join(' '),
      },
      'El universo admite hasta 40 tickers.',
    ],
  ])('explica qué corregir: %j', (patch, error) => {
    expect(buildRequest(form(patch))).toEqual({ error })
  })

  it('separa tickers por comas, espacios o punto y coma', () => {
    expect(parseTickers(' brk.b,  aapl\nnvda;aapl ')).toEqual(['BRK.B', 'AAPL', 'NVDA'])
  })
})

describe('resultado', () => {
  const line = (key: BacktestLine['key'], cagr: number | null) => ({ key, cagr }) as BacktestLine

  it('resalta el mejor CAGR solo si hay un ganador claro', () => {
    expect(bestLine([line('strategy', 0.12), line('benchmark', 0.1)])).toBe('strategy')
    expect(bestLine([line('strategy', 0.1), line('benchmark', 0.1)])).toBeNull()
    expect(bestLine([line('strategy', null), line('benchmark', 0.1)])).toBeNull()
  })
})
