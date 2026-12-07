import { describe, expect, it } from 'vitest'

import type { IntradaySeries } from '../../api/client'
import type { ChartColors } from '../../lib/theme-context'
import { changeBounds, hourMarks, intradayOption, sessionStarts, toChanges } from './intradayChart'

const colors = {
  surface: '#fff',
  ink: '#000',
  ink2: '#555',
  muted: '#777',
  grid: '#eee',
  axis: '#ccc',
  candleUp: '#0a0',
  candleDown: '#e00',
} as ChartColors

// Lunes 9:30-10:15 y martes 9:30-9:45, hora de Nueva York (EST = UTC-5).
const slots = [
  '2025-03-03T14:30:00Z',
  '2025-03-03T14:45:00Z',
  '2025-03-03T15:00:00Z',
  '2025-03-03T15:15:00Z',
  '2025-03-04T14:30:00Z',
  '2025-03-04T14:45:00Z',
]
const series: IntradaySeries = {
  ticker: 'DEMO',
  reference: 100,
  prices: [101, 99, 102, null, 98, null],
  last: 98,
  change: -0.02,
}

interface Axis {
  axisLabel: { interval: (i: number) => boolean; formatter: (v: string | number) => string }
  splitLine: { interval: (i: number) => boolean }
}
interface Option {
  xAxis: Axis
  yAxis: Axis & { min: number; max: number }
  series: { data: (number | null)[]; lineStyle?: { color: string } }[]
  tooltip: { formatter: (p: { dataIndex: number; seriesType: string }[]) => string }
}

const round = (values: (number | null)[]) =>
  values.map((v) => (v == null ? null : Number(v.toFixed(6))))

describe('gráfica intradía', () => {
  it('marca el inicio de cada sesión y las horas en punto', () => {
    expect([...sessionStarts(slots)]).toEqual([0, 4])
    expect([...hourMarks(slots)]).toEqual([2])
  })

  it('mide el cambio contra el cierre anterior y deja ver el 0 %', () => {
    expect(round(toChanges(series))).toEqual([0.01, -0.01, 0.02, null, -0.02, null])
    // Sin cierre anterior, la base es la primera barra.
    expect(toChanges({ ...series, reference: null })[1]).toBeCloseTo(99 / 101 - 1)
    const { min, max } = changeBounds([0.01, 0.03])
    expect(min).toBeLessThan(0)
    expect(max).toBeGreaterThan(0.03)
  })

  it('día: horas pares en el eje, línea del color del cambio y punto en la última barra', () => {
    const option = intradayOption(colors, slots, series, '1D') as unknown as Option
    expect(slots.map((_, i) => option.xAxis.axisLabel.interval(i))).toEqual([
      false,
      false,
      true, // 10:00
      false,
      false,
      false,
    ])
    expect(option.xAxis.axisLabel.formatter(slots[2])).toBe('10:00')
    expect(option.series[0].lineStyle?.color).toBe('#e00')
    expect(round(option.series[1].data)).toEqual([null, null, null, null, -0.02, null])
    expect(option.yAxis.axisLabel.formatter(0.01)).toBe('+1.0 %')
    const tip = option.tooltip.formatter([{ dataIndex: 2, seriesType: 'line' }])
    expect(tip).toContain('<b>$102.00</b>')
    expect(tip).toContain('+2.0')
    expect(option.tooltip.formatter([{ dataIndex: 3, seriesType: 'line' }])).toBe('')
  })

  it('semana: el día en el eje al empezar cada sesión', () => {
    const option = intradayOption(colors, slots, series, '1S') as unknown as Option
    expect(slots.map((_, i) => option.xAxis.splitLine.interval(i))).toEqual([
      true,
      false,
      false,
      false,
      true,
      false,
    ])
    expect(option.xAxis.axisLabel.formatter(slots[4])).toBe('mar 4')
  })
})
