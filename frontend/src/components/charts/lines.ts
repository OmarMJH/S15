import type { ChartColors } from '../../lib/theme-context'
import { axisStyle, baseOption, type ChartOption } from './options'

function timeAxis(colors: ChartColors, dates: string[]) {
  return {
    type: 'category' as const,
    data: dates,
    ...axisStyle(colors),
    splitLine: { show: false },
    axisLabel: { color: colors.muted, fontSize: 11, formatter: (d: string) => d.slice(0, 7) },
  }
}

/** Líneas en el tiempo con un solo eje Y (riesgo, portafolio). */
export function lineChart(
  colors: ChartColors,
  dates: string[],
  series: { name: string; data: (number | null)[]; area?: boolean }[],
  format: (v: number) => string,
  legend = true,
): ChartOption {
  return {
    ...baseOption(colors),
    legend: { ...(baseOption(colors).legend as object), show: legend },
    grid: { left: 8, right: 16, top: legend ? 28 : 12, bottom: 8, containLabel: true },
    tooltip: { ...(baseOption(colors).tooltip as object), trigger: 'axis', valueFormatter: format },
    xAxis: timeAxis(colors, dates),
    yAxis: {
      type: 'value',
      scale: true,
      ...axisStyle(colors),
      axisLabel: { color: colors.muted, fontSize: 11, formatter: format },
    },
    series: series.map((s, i) => ({
      name: s.name,
      type: 'line',
      data: s.data,
      showSymbol: false,
      lineStyle: { width: 2, color: colors.series[i] },
      itemStyle: { color: colors.series[i] },
      areaStyle: s.area ? { color: `${colors.series[i]}33` } : undefined,
    })),
  }
}
