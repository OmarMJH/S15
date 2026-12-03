import { useState } from 'react'

import type { ImportResult, ImportRow } from '../../api/client'
import { useImportPreview, useImportTransactions } from '../../api/hooks'
import { downloadCsv } from '../../lib/download'
import { formatDate, formatQuantity, formatValue } from '../../lib/format'
import { CSV_TEMPLATE, decodeCsv, TYPE_LABELS } from '../../lib/portfolio'
import { useTickerLoader } from '../../lib/useTickerLoader'
import { LoadProgress } from '../compare/parts'
import { Button, ErrorState, Loading } from '../ui'

const STATUS: Record<ImportRow['status'], { icon: string; label: string; cls: string }> = {
  new: { icon: '+', label: 'nueva', cls: 'text-up' },
  duplicate: { icon: '=', label: 'ya registrada, se omite', cls: 'text-ink-muted' },
  error: { icon: '✗', label: 'error', cls: 'text-down' },
}
const ORDER: ImportRow['status'][] = ['error', 'new', 'duplicate']

const count = (n: number, one: string, many: string) => `${String(n)} ${n === 1 ? one : many}`

function Rows({ rows }: { rows: ImportRow[] }) {
  // Los errores primero: son lo que hay que resolver.
  const sorted = [...rows].sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status))
  return (
    <div className="max-h-96 overflow-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">Renglones del archivo</caption>
        <thead>
          <tr className="border-b border-line text-left text-xs text-ink-2">
            {['Renglón', 'Estado', 'Fecha', 'Tipo', 'Ticker', 'Cantidad', 'Precio', 'Monto'].map(
              (h) => (
                <th key={h} scope="col" className="px-2 py-1.5 font-medium">
                  {h}
                </th>
              ),
            )}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r) => {
            const s = STATUS[r.status]
            return (
              <tr key={r.line} className="border-b border-line/60 align-top last:border-0">
                <td className="px-2 py-1 text-ink-muted">{r.line}</td>
                <td className={`px-2 py-1 ${s.cls}`}>
                  <span aria-hidden>{s.icon}</span> {r.error ?? s.label}
                </td>
                <td className="px-2 py-1 whitespace-nowrap">{formatDate(r.date)}</td>
                <td className="px-2 py-1">{r.type ? TYPE_LABELS[r.type] : '—'}</td>
                <td className="px-2 py-1">{r.ticker ?? '—'}</td>
                <td className="px-2 py-1">{formatQuantity(r.quantity)}</td>
                <td className="px-2 py-1">{formatValue(r.price, 'per_share')}</td>
                <td className="px-2 py-1">{formatValue(r.amount, 'per_share')}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function Summary({ result }: { result: ImportResult }) {
  return (
    <p className="text-sm text-ink">
      {count(result.new, 'transacción nueva', 'transacciones nuevas')}
      {result.duplicates > 0 && ` · ${count(result.duplicates, 'ya registrada', 'ya registradas')}`}
      {result.errors > 0 && (
        <strong className="font-semibold text-down">
          {' '}
          · {count(result.errors, 'renglón con error', 'renglones con error')}
        </strong>
      )}
    </p>
  )
}

/** Importación en dos pasos: revisar el archivo y, si no hay errores, guardarlo completo. */
export function ImportPanel({ onClose }: { onClose: () => void }) {
  const [file, setFile] = useState<{ name: string; csv: string } | null>(null)
  const preview = useImportPreview(file?.csv ?? null)
  const save = useImportTransactions()
  const pending = preview.data?.pending_tickers ?? []
  const loader = useTickerLoader(pending, () => {
    void preview.refetch()
  })
  const saved = save.data
  const done = saved?.errors === 0
  const result = saved?.errors ? saved : preview.data

  return (
    <div className="space-y-3">
      <p className="text-xs text-ink-2">
        Columnas: <code>fecha, tipo, ticker, cantidad, precio, comision, monto, notas</code>. Tipos:
        compra, venta, dividendo, depósito y retiro. Fechas como 2025-01-31. Importar dos veces el
        mismo archivo no duplica nada.{' '}
        <button
          type="button"
          className="text-accent underline"
          onClick={() => {
            downloadCsv(CSV_TEMPLATE, 'plantilla-portafolio.csv')
          }}
        >
          Descargar plantilla
        </button>
      </p>
      <label className="block text-xs text-ink-2">
        Archivo CSV
        <input
          type="file"
          accept=".csv,text/csv"
          className="mt-1 block w-full text-sm text-ink file:mr-3 file:rounded-md file:border file:border-line file:bg-surface file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-ink"
          onChange={(e) => {
            const chosen = e.target.files?.[0]
            save.reset()
            if (!chosen) {
              setFile(null)
              return
            }
            void chosen.arrayBuffer().then((bytes) => {
              setFile({ name: chosen.name, csv: decodeCsv(bytes) })
            })
          }}
        />
      </label>

      {file && preview.isPending && <Loading label="Revisando el archivo…" />}
      {preview.error && <ErrorState error={preview.error} />}
      {save.error && <ErrorState error={save.error} />}
      {done ? (
        <p role="status" className="text-sm text-ink">
          ✓ {count(saved.imported, 'transacción importada', 'transacciones importadas')} de{' '}
          {file?.name}.
        </p>
      ) : (
        file &&
        !preview.error &&
        result && (
          <>
            <LoadProgress
              pending={pending}
              total={Math.max(loader.attempted, pending.length)}
              loader={loader}
            />
            <Summary result={result} />
            <Rows rows={result.rows} />
          </>
        )
      )}
      <div className="flex gap-2">
        {!done && file && result && (
          <Button
            variant="primary"
            disabled={save.isPending || result.errors > 0 || result.new === 0 || pending.length > 0}
            onClick={() => {
              save.mutate(file.csv)
            }}
          >
            {save.isPending
              ? 'Importando…'
              : `Importar ${count(result.new, 'transacción', 'transacciones')}`}
          </Button>
        )}
        <Button onClick={onClose}>Cerrar</Button>
      </div>
    </div>
  )
}
