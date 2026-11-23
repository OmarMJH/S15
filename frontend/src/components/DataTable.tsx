import { useTable, type RowData } from '@tanstack/react-table'

import { cx } from '../lib/cx'
import { tableFeatureSet, type Column } from '../lib/table'

/** Tabla ordenable (TanStack Table v9). `columns` y `data` deben ser estables. */
export function DataTable<T extends RowData>({
  columns,
  data,
  caption,
  empty = 'Sin datos',
}: {
  columns: Column<T>[]
  data: T[]
  caption: string
  empty?: string
}) {
  const table = useTable({ features: tableFeatureSet, columns, data })

  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id} className="border-b border-line">
              {group.headers.map((header) => {
                const sorted = header.column.getIsSorted()
                const canSort = header.column.getCanSort()
                return (
                  <th
                    key={header.id}
                    scope="col"
                    aria-sort={
                      sorted === 'asc' ? 'ascending' : sorted === 'desc' ? 'descending' : 'none'
                    }
                    className="px-2 py-1.5 text-left text-xs font-medium whitespace-nowrap text-ink-2"
                  >
                    {header.isPlaceholder ? null : canSort ? (
                      <button
                        type="button"
                        onClick={header.column.getToggleSortingHandler()}
                        className="inline-flex items-center gap-1 hover:text-ink"
                      >
                        <table.FlexRender header={header} />
                        <span aria-hidden className="text-ink-muted">
                          {sorted === 'asc' ? '↑' : sorted === 'desc' ? '↓' : '↕'}
                        </span>
                      </button>
                    ) : (
                      <table.FlexRender header={header} />
                    )}
                  </th>
                )
              })}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.length === 0 ? (
            <tr>
              <td colSpan={columns.length} className="px-2 py-4 text-center text-xs text-ink-muted">
                {empty}
              </td>
            </tr>
          ) : (
            table.getRowModel().rows.map((row) => (
              <tr key={row.id} className="border-b border-line/60 last:border-0">
                {row.getAllCells().map((cell) => (
                  <td key={cell.id} className={cx('px-2 py-1.5 align-top')}>
                    <table.FlexRender cell={cell} />
                  </td>
                ))}
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  )
}
