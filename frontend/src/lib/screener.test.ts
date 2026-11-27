import { describe, expect, it } from 'vitest'

import type { FieldDef, ScreenFilter, WatchlistItem } from '../api/client'
import { watchlist } from '../test/fixtures'
import {
  applyFilters,
  describeFilter,
  parseBound,
  sortItems,
  toCsv,
  toggleFilter,
  toggleInValue,
} from './screener'

const [demo, spy] = watchlist.items
const other: WatchlistItem = {
  ...demo,
  ticker: 'KO',
  name: 'Coca-Cola, "Co"',
  sector: 'Consumo básico',
  altman_zone: 'gris',
  tags: [2],
  values: { ...demo.values, pe: 14, dividend_yield: 0.031, return_1y: -0.05 },
  flags: { above_sma200: false },
}
const items = [demo, spy, other]
const fields = new Map<string, FieldDef>([
  ['pe', { key: 'pe', label: 'P/E (TTM)', format: 'multiple' }],
  ['dividend_yield', { key: 'dividend_yield', label: 'Dividend yield', format: 'percent' }],
])

describe('filtros', () => {
  it('rango inclusivo; un N/A no cumple', () => {
    const tickers = (f: ScreenFilter[]) => applyFilters(items, f).map((i) => i.ticker)
    expect(tickers([{ kind: 'range', field: 'pe', max: 15 }])).toEqual(['KO'])
    expect(tickers([{ kind: 'range', field: 'pe', min: 14, max: 27.4 }])).toEqual(['DEMO', 'KO'])
    expect(tickers([{ kind: 'range', field: 'pe' }])).toEqual(['DEMO', 'KO']) // SPY es N/A
  })

  it('señales, sector, zona y etiquetas', () => {
    const tickers = (f: ScreenFilter[]) => applyFilters(items, f).map((i) => i.ticker)
    expect(tickers([{ kind: 'flag', field: 'above_sma200' }])).toEqual(['DEMO', 'SPY'])
    expect(tickers([{ kind: 'in', field: 'sector', values: ['Consumo básico', 'Salud'] }])).toEqual(
      ['KO'],
    )
    expect(tickers([{ kind: 'in', field: 'altman_zone', values: ['gris'] }])).toEqual(['KO'])
    expect(tickers([{ kind: 'in', field: 'tags', values: ['1', '2'] }])).toEqual(['DEMO', 'KO'])
    // Todos los filtros a la vez (y).
    expect(
      tickers([
        { kind: 'flag', field: 'above_sma200' },
        { kind: 'range', field: 'pe', max: 30 },
      ]),
    ).toEqual(['DEMO'])
  })

  it('agrega y quita filtros y valores', () => {
    const pe: ScreenFilter = { kind: 'range', field: 'pe', max: 15 }
    expect(toggleFilter(toggleFilter([], pe), pe)).toEqual([])
    let f = toggleInValue([pe], 'sector', 'Salud')
    f = toggleInValue(f, 'sector', 'Energía')
    expect(f).toEqual([pe, { kind: 'in', field: 'sector', values: ['Salud', 'Energía'] }])
    f = toggleInValue(toggleInValue(f, 'sector', 'Salud'), 'sector', 'Energía')
    expect(f).toEqual([pe])
  })

  it('describe cada filtro con el formato de su campo', () => {
    const flags = new Map([['above_sma200', 'Precio > SMA 200']])
    const tags = new Map(watchlist.tags.map((t) => [t.id, t]))
    const d = (f: ScreenFilter) => describeFilter(f, fields, flags, tags).replace(/\s/g, ' ')
    expect(d({ kind: 'range', field: 'pe', max: 15 })).toBe('P/E (TTM) ≤ 15.0x')
    expect(d({ kind: 'range', field: 'dividend_yield', min: 0.03, max: 0.08 })).toBe(
      'Dividend yield entre 3.0 % y 8.0 %',
    )
    expect(d({ kind: 'range', field: 'rsi_14', max: 30 })).toBe('RSI < 30')
    expect(d({ kind: 'flag', field: 'above_sma200' })).toBe('Precio > SMA 200')
    expect(d({ kind: 'in', field: 'tags', values: ['1', '2'] })).toBe(
      'Etiqueta: dividendos o en vigilancia',
    )
  })
})

describe('orden y CSV', () => {
  it('ordena con los N/A al final en ambas direcciones', () => {
    const asc = sortItems(items, { field: 'pe', desc: false }).map((i) => i.ticker)
    const desc = sortItems(items, { field: 'pe', desc: true }).map((i) => i.ticker)
    expect(asc).toEqual(['KO', 'DEMO', 'SPY'])
    expect(desc).toEqual(['DEMO', 'KO', 'SPY'])
    expect(sortItems(items, { field: 'sector', desc: false }).map((i) => i.ticker)).toEqual([
      'KO',
      'SPY',
      'DEMO',
    ])
  })

  it('exporta porcentajes en puntos y escapa comillas', () => {
    const csv = toCsv([other, spy], [...fields.values()])
    expect(csv.split('\n')).toEqual([
      'Ticker,Nombre,Sector,P/E (TTM),Dividend yield (%)',
      'KO,"Coca-Cola, ""Co""",Consumo básico,14,3.1',
      'SPY,SPDR S&P 500 ETF,ETF,,0.3',
      '',
    ])
  })

  it('interpreta los límites que escribe el usuario', () => {
    expect(parseBound('15', 'percent')).toBe(0.15)
    expect(parseBound('2,5', 'multiple')).toBe(2.5)
    expect(parseBound('', 'ratio')).toBeNull()
    expect(parseBound('abc', 'ratio')).toBeNull()
  })
})
