import type { EChartsCoreOption } from 'echarts/core'

import type { ChartColors } from '../../lib/theme-context'

export type ChartOption = EChartsCoreOption

/** Estilo común: ejes y retícula recesivos, tooltip con la superficie del tema. */
export function baseOption(colors: ChartColors): ChartOption {
  return {
    animation: false,
    textStyle: {
      color: colors.ink2,
      fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif',
    },
    grid: { left: 8, right: 16, top: 28, bottom: 8, containLabel: true },
    tooltip: {
      backgroundColor: colors.surface,
      borderColor: colors.grid,
      textStyle: { color: colors.ink, fontSize: 12 },
      confine: true,
    },
    legend: {
      top: 0,
      left: 0,
      icon: 'roundRect',
      itemWidth: 10,
      itemHeight: 10,
      textStyle: { color: colors.ink2 },
    },
  }
}

export function axisStyle(colors: ChartColors) {
  return {
    axisLine: { lineStyle: { color: colors.axis } },
    axisTick: { show: false },
    axisLabel: { color: colors.muted, fontSize: 11 },
    splitLine: { lineStyle: { color: colors.grid } },
  }
}
