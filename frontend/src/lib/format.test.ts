import { describe, expect, it } from 'vitest'

import {
  abbreviate,
  EMPTY,
  formatChange,
  formatDate,
  formatFull,
  formatMarketMoment,
  formatMarketTime,
  formatMarketWeekday,
  formatSessionDay,
  formatValue,
  trend,
} from './format'

// Intl usa espacios no separables; se normalizan para comparar.
const n = (s: string) => s.replace(/\s/g, ' ')

describe('abbreviate', () => {
  it('usa B para miles de millones, M y K', () => {
    expect(n(abbreviate(1_234_567_890))).toBe('1.2 B')
    expect(n(abbreviate(350_000_000))).toBe('350.0 M')
    expect(n(abbreviate(12_300))).toBe('12.3 K')
    expect(n(abbreviate(3_400_000_000_000))).toBe('3.4 T')
    expect(n(abbreviate(-2_500_000))).toBe('-2.5 M')
  })

  it('no abrevia valores menores a mil', () => {
    expect(abbreviate(999)).toBe('999')
    expect(abbreviate(1.234)).toBe('1.23')
  })
})

describe('formatValue', () => {
  it('moneda abreviada y con centavos para montos chicos', () => {
    expect(n(formatValue(2_950_000_000_000, 'currency'))).toBe('$3.0 T')
    expect(n(formatValue(1_500_000, 'currency'))).toBe('$1.5 M')
    expect(formatValue(342.56, 'currency')).toBe('$342.56')
    expect(n(formatValue(-45_000_000, 'currency'))).toBe('-$45.0 M')
  })

  it('porcentaje con 1 decimal, múltiplo con x, ratio, días y por acción', () => {
    expect(n(formatValue(0.1234, 'percent'))).toBe('12.3 %')
    expect(n(formatValue(-0.005, 'percent'))).toBe('-0.5 %')
    expect(formatValue(15.345, 'multiple')).toBe('15.3x')
    expect(formatValue(1.5, 'ratio')).toBe('1.50')
    expect(n(formatValue(45.6, 'days'))).toBe('46 días')
    expect(formatValue(6.08, 'per_share')).toBe('$6.08')
    expect(n(formatValue(15_200_000_000, 'shares'))).toBe('15.2 B')
  })

  it('el número nunca se separa de su unidad al cortar la línea', () => {
    expect(formatValue(0.1234, 'percent')).toBe('12.3\u00a0%')
    expect(formatValue(1_500_000, 'currency')).toBe('$1.5\u00a0M')
    expect(formatValue(45.6, 'days')).toBe('46\u00a0días')
  })

  it('valores faltantes o no finitos', () => {
    expect(formatValue(null, 'percent')).toBe(EMPTY)
    expect(formatValue(undefined, 'currency')).toBe(EMPTY)
    expect(formatValue(Number.POSITIVE_INFINITY, 'multiple')).toBe(EMPTY)
  })
})

describe('formatFull', () => {
  it('muestra la cifra completa para el tooltip', () => {
    expect(formatFull(1_234_567_890)).toBe('$1,234,567,890')
    expect(formatFull(15_200_000_000, 'shares')).toBe('15,200,000,000')
  })
})

describe('formatChange y trend', () => {
  it('acompaña el color con signo y flecha', () => {
    expect(n(formatChange(0.0123))).toBe('▲ +1.2 %')
    expect(n(formatChange(-0.019))).toBe('▼ -1.9 %')
    expect(n(formatChange(0))).toBe('■ 0.0 %')
    expect(formatChange(-6.65, 'per_share')).toBe('▼ -$6.65')
    expect(trend(null)).toBe('flat')
  })
})

describe('formatDate', () => {
  it('fecha corta en español sin desfase de zona horaria', () => {
    expect(formatDate('2026-11-20')).toMatch(/^20 nov 2026$/)
    expect(formatDate(null)).toBe(EMPTY)
    expect(formatDate('no-es-fecha')).toBe(EMPTY)
  })
})

describe('hora del mercado', () => {
  it('en hora de Nueva York, con el día solo si no es hoy', () => {
    // 16:00 UTC del martes 4-mar-2025 son las 11:00 en Nueva York (EST).
    expect(formatMarketTime('2025-03-04T16:00:00Z')).toBe('11:00')
    expect(formatMarketMoment('2025-03-04T16:00:00Z', new Date('2025-03-04T20:00:00Z'))).toBe(
      '11:00',
    )
    expect(n(formatMarketMoment('2025-03-04T16:00:00Z', new Date('2025-03-05T15:00:00Z')))).toMatch(
      /^martes 4 de mar, 11:00$/,
    )
    expect(formatMarketTime(null)).toBe(EMPTY)
    expect(formatMarketMoment('no-es-fecha')).toBe(EMPTY)
  })

  it('días de sesión para ejes y encabezados', () => {
    // 3:00 UTC del miércoles todavía es martes en Nueva York.
    expect(n(formatMarketWeekday('2025-03-05T03:00:00Z'))).toBe('mar 4')
    expect(n(formatSessionDay('2025-03-04'))).toBe('martes 4 de mar')
    expect(formatSessionDay(null)).toBe(EMPTY)
    expect(formatMarketWeekday('x')).toBe(EMPTY)
  })
})

describe('conteos', () => {
  it('sin decimales', () => {
    expect(formatValue(12, 'count')).toBe('12')
    expect(formatValue(1234.4, 'count')).toBe('1,234')
  })
})
