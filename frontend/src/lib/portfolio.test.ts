import { describe, expect, it } from 'vitest'

import { transactions } from '../test/fixtures'
import {
  decodeCsv,
  parseDecimal,
  plainNumber,
  rangeStart,
  rebase,
  todayIso,
  transactionsToCsv,
} from './portfolio'

describe('captura', () => {
  it.each([
    ['10', '10'],
    ['$1,234.50', '1234.50'],
    [' .5 ', '.5'],
    ['', null],
    ['1,5', undefined],
    ['-3', undefined],
    ['1e3', undefined],
    ['abc', undefined],
  ])('parseDecimal(%j) → %j', (text, expected) => {
    expect(parseDecimal(text)).toBe(expected)
  })

  it('escribe los números sin notación científica ni ceros de más', () => {
    expect([1e-7, 1000, 0.5, 242.21, 0].map(plainNumber)).toEqual([
      '0.0000001',
      '1000',
      '0.5',
      '242.21',
      '0',
    ])
  })

  it('usa la fecha local, no la UTC', () => {
    expect(todayIso(new Date(2026, 11, 3, 23, 30))).toBe('2026-12-03')
  })
})

describe('CSV', () => {
  it('exporta en el formato que se importa, de lo más antiguo a lo más reciente', () => {
    expect(transactionsToCsv(transactions).split('\n')).toEqual([
      'fecha,tipo,ticker,cantidad,precio,comision,monto,notas',
      '2024-01-02,deposito,,,,,5000,',
      '2024-05-01,compra,DEMO,10,900.5,1.5,,"con coma, y más"',
      '2024-07-01,venta,DEMO,40,120,,,',
      '',
    ])
  })

  it('lee UTF-8 y el Windows-1252 de Excel', () => {
    const utf8 = new TextEncoder().encode('depósito')
    const ansi = new Uint8Array([100, 101, 112, 0xf3, 115, 105, 116, 111])
    expect(decodeCsv(utf8.buffer)).toBe('depósito')
    expect(decodeCsv(ansi.buffer)).toBe('depósito')
  })
})

describe('series', () => {
  it('el rango empieza en el último dato anterior o igual a su fecha', () => {
    const dates = ['2024-05-30', '2024-11-29', '2024-12-02', '2025-05-31']
    expect(rangeStart(dates, '6M')).toBe(1) // 30 de noviembre fue sábado
    expect(rangeStart(dates, '1A')).toBe(0)
    expect(rangeStart(dates, '5A')).toBe(0) // más largo que la historia
    expect(rangeStart(dates, 'TODO')).toBe(0)
    expect(rangeStart([], '1A')).toBe(0)
  })

  it('rebasa en 100 desde el primer valor visible', () => {
    expect(rebase([100, 200, null, 300], 1)).toEqual([100, null, 150])
    expect(rebase([null, 50, 75], 0)).toEqual([null, 100, 150])
    expect(rebase([null], 0)).toEqual([null])
  })
})
