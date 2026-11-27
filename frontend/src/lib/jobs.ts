/** Resumen legible de las estadísticas de un job: "2 actualizados · 10 al día". */
export function runSummary(stats: Record<string, number>): string {
  const parts: [string, string][] = [
    ['updated', 'actualizados'],
    ['fresh', 'al día'],
    ['unchanged', 'sin filing nuevo'],
    ['failed', 'con error'],
    ['not_configured', 'sin configurar'],
    ['skipped', 'omitidos (ETF o 20-F)'],
  ]
  return parts
    .filter(([key]) => (stats[key] ?? 0) > 0)
    .map(([key, label]) => `${String(stats[key])} ${label}`)
    .join(' · ')
}
