import { createContext, useContext, useMemo } from 'react'

export type ThemePreference = 'system' | 'light' | 'dark'
export type ResolvedTheme = 'light' | 'dark'

export interface ThemeContextValue {
  preference: ThemePreference
  resolved: ResolvedTheme
  setPreference: (value: ThemePreference) => void
}

export const ThemeContext = createContext<ThemeContextValue | null>(null)

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext)
  if (!ctx) throw new Error('useTheme requiere ThemeProvider')
  return ctx
}

/** Colores de las gráficas, leídos de las variables CSS del tema activo. */
export interface ChartColors {
  theme: ResolvedTheme
  surface: string
  ink: string
  ink2: string
  muted: string
  grid: string
  axis: string
  series: string[]
  up: string
  down: string
  candleUp: string
  candleDown: string
  divNeg: string
  divMid: string
  divPos: string
}

/** Lee los tokens de color; `theme` es el tema ya aplicado en `<html>`. */
export function readChartColors(theme: ResolvedTheme): ChartColors {
  const style = getComputedStyle(document.documentElement)
  const v = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback
  return {
    theme,
    surface: v('--surface', '#fcfcfb'),
    ink: v('--ink', '#0b0b0b'),
    ink2: v('--ink-2', '#52514e'),
    muted: v('--ink-muted', '#6f6d68'),
    grid: v('--grid', '#e1e0d9'),
    axis: v('--axis', '#c3c2b7'),
    series: [1, 2, 3, 4, 5, 6].map((i) => v(`--series-${String(i)}`, '#2a78d6')),
    up: v('--up', '#006300'),
    down: v('--down', '#c03131'),
    candleUp: v('--candle-up', '#008300'),
    candleDown: v('--candle-down', '#e34948'),
    divNeg: v('--div-neg', '#e34948'),
    divMid: v('--div-mid', '#f0efec'),
    divPos: v('--div-pos', '#2a78d6'),
  }
}

/** Colores del tema; se recalculan al cambiar entre claro y oscuro. */
export function useChartColors(): ChartColors {
  const { resolved } = useTheme()
  return useMemo(() => readChartColors(resolved), [resolved])
}
