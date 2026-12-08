import { describe, expect, it } from 'vitest'

import { isIntradayRange, marketClockSeconds, RANGES } from './priceChartConfig'

describe('rangos de la gráfica de precio', () => {
  it('1D y 1S van primero y son intradía', () => {
    expect(RANGES.map((r) => r.value).slice(0, 3)).toEqual(['1D', '1S', '1M'])
    expect(isIntradayRange('1S')).toBe(true)
    expect(isIntradayRange('1M')).toBe(false)
  })

  it('el eje queda en hora de Nueva York, con o sin horario de verano', () => {
    // EST (UTC-5) y EDT (UTC-4): las dos son las 9:30 en Nueva York.
    expect(marketClockSeconds('2025-03-04T14:30:00Z')).toBe(Date.UTC(2025, 2, 4, 9, 30) / 1000)
    expect(marketClockSeconds('2025-03-10T13:30:00Z')).toBe(Date.UTC(2025, 2, 10, 9, 30) / 1000)
  })
})
