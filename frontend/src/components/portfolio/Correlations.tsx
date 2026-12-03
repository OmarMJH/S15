import type { PortfolioAnalysis } from '../../api/client'
import { divergingColor, readableOn } from '../../lib/color'
import { useChartColors } from '../../lib/theme-context'

/** Matriz de correlaciones como tabla: se lee igual sin color y con lector de pantalla. */
export function CorrelationMatrix({
  data,
}: {
  data: NonNullable<PortfolioAnalysis['correlations']>
}) {
  const colors = useChartColors()
  const style = (value: number) => {
    const background = divergingColor(value, 1, colors.divNeg, colors.divMid, colors.divPos)
    return { backgroundColor: background, color: readableOn(background, '#0b0b0b', '#ffffff') }
  }
  return (
    <div className="overflow-x-auto">
      <table className="border-separate border-spacing-0.5 text-sm">
        <caption className="sr-only">Correlación entre posiciones</caption>
        <thead>
          <tr>
            <td />
            {data.tickers.map((t) => (
              <th key={t} scope="col" className="px-2 py-1 text-xs font-medium text-ink-2">
                {t}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.tickers.map((row, i) => (
            <tr key={row}>
              <th scope="row" className="pr-2 text-left text-xs font-medium text-ink-2">
                {row}
              </th>
              {data.matrix[i].map((value, j) => (
                <td
                  key={data.tickers[j]}
                  className="min-w-14 rounded px-2 py-1.5 text-center"
                  style={value === null || i === j ? undefined : style(value)}
                  title={`${row} y ${data.tickers[j]}`}
                >
                  {i === j ? (
                    <span className="text-ink-muted">—</span>
                  ) : value === null ? (
                    <span
                      className="text-ink-muted"
                      title="N/A: menos de 60 sesiones en común"
                      aria-label="N/A, menos de 60 sesiones en común"
                    >
                      N/A
                    </span>
                  ) : (
                    value.toFixed(2)
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
