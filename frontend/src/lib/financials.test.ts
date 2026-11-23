import { describe, expect, it } from 'vitest'

import { cagr, commonSize, meanStd, toCsv, yoy } from './financials'

describe('yoy', () => {
  it('anual contra el periodo anterior', () => {
    const out = yoy([100, 110, 121], 1)
    expect(out[0]).toBeNull()
    expect(out[1]).toBeCloseTo(0.1)
    expect(out[2]).toBeCloseTo(0.1)
  })

  it('trimestral contra el mismo trimestre del año anterior', () => {
    const out = yoy([10, 11, 12, 13, 20, 22], 4)
    expect(out.slice(0, 4)).toEqual([null, null, null, null])
    expect(out[4]).toBeCloseTo(1)
    expect(out[5]).toBeCloseTo(1)
  })

  it('base ≤ 0 o faltante es N/A', () => {
    expect(yoy([-5, 10, null, 4], 1)).toEqual([null, null, null, null])
  })
})

describe('cagr', () => {
  it('calcula la tasa compuesta', () => {
    expect(cagr([100, 110, 121], 2)).toBeCloseTo(0.1)
  })

  it('N/A con historia corta o extremos ≤ 0', () => {
    expect(cagr([100, 121], 3)).toBeNull()
    expect(cagr([-1, 50, 100], 2)).toBeNull()
    expect(cagr([100, 50, null], 2)).toBeNull()
  })
})

describe('commonSize', () => {
  it('expresa cada valor como fracción de la base', () => {
    expect(commonSize([40, null, 30], [100, 100, 0])).toEqual([0.4, null, null])
  })
})

describe('toCsv', () => {
  it('escapa comas y comillas y deja vacíos los faltantes', () => {
    const csv = toCsv(
      ['FY2023', 'FY2024'],
      [
        { label: 'Ingresos', values: [100, 110.5] },
        { label: 'Gastos de venta, generales y de administración', values: [null, 20] },
        { label: 'Nota "x"', values: [1, 2] },
      ],
    )
    expect(csv).toBe(
      'Partida,FY2023,FY2024\n' +
        'Ingresos,100,110.5\n' +
        '"Gastos de venta, generales y de administración",,20\n' +
        '"Nota ""x""",1,2\n',
    )
  })
})

describe('meanStd', () => {
  it('media y desviación muestral', () => {
    const out = meanStd([2, 4, 4, 4, 5, 5, 7, 9])
    expect(out?.mean).toBeCloseTo(5)
    expect(out?.std).toBeCloseTo(2.138, 3)
    expect(meanStd([1, null])).toBeNull()
  })
})
