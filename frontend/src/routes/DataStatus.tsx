import { Link } from 'react-router'

import type { DataStatus as DataStatusData } from '../api/client'
import { useDataStatus } from '../api/hooks'
import { DataTable } from '../components/DataTable'
import type { Column } from '../lib/table'
import { Card, ErrorState, Loading } from '../components/ui'
import { datasetLabel } from '../lib/labels'
import { formatDateTime } from '../lib/format'

type Provider = DataStatusData['providers'][number]
type Dataset = DataStatusData['datasets'][number]
type Issue = DataStatusData['issues'][number]

const ISSUE_LABELS: Record<string, string> = {
  ohlc_inconsistente: 'OHLC incoherente',
  precio_no_positivo: 'Precio ≤ 0',
  volumen_negativo: 'Volumen negativo',
  salto_sin_split: 'Salto > 50 % sin split',
  dias_faltantes: 'Días hábiles faltantes',
  balance_no_cuadra: 'Activo ≠ pasivo + capital',
  signo_inesperado: 'Signo inesperado',
  periodo_faltante: 'Periodo faltante',
  concepto_sin_datos: 'Concepto sin datos',
  fin_de_periodo_ambiguo: 'Cierre de periodo ambiguo',
  sin_datos_xbrl: 'Sin datos XBRL',
  escala_acciones_corregida: 'Escala de acciones corregida',
  emisora_sucesora: 'Cambio de CIK (8-K12B)',
}

const providerColumns: Column<Provider>[] = [
  { accessorKey: 'name', header: 'Proveedor' },
  {
    accessorKey: 'configured',
    header: 'Estado',
    cell: ({ row }) =>
      row.original.configured ? (
        <span className="text-up">✓ configurado</span>
      ) : (
        <span className="text-ink-2">✗ {row.original.note ?? 'no configurado'}</span>
      ),
  },
  { accessorKey: 'limit', header: 'Límite', enableSorting: false },
  { accessorKey: 'calls_24h', header: 'Llamadas 24 h' },
  {
    accessorKey: 'errors_24h',
    header: 'Errores 24 h',
    cell: ({ row }) => (
      <span className={row.original.errors_24h > 0 ? 'text-down' : undefined}>
        {row.original.errors_24h}
      </span>
    ),
  },
  {
    accessorKey: 'last_call_at',
    header: 'Última llamada',
    cell: ({ row }) => formatDateTime(row.original.last_call_at),
  },
]

const datasetColumns: Column<Dataset>[] = [
  {
    accessorKey: 'ticker',
    header: 'Ticker',
    cell: ({ row }) =>
      row.original.ticker ? (
        <Link className="text-accent underline" to={`/empresa/${row.original.ticker}/resumen`}>
          {row.original.ticker}
        </Link>
      ) : (
        <span className="text-ink-muted">global</span>
      ),
  },
  {
    accessorKey: 'dataset',
    header: 'Dataset',
    cell: ({ row }) => datasetLabel(row.original.dataset),
  },
  { accessorKey: 'source', header: 'Fuente', cell: ({ row }) => row.original.source ?? '—' },
  {
    accessorKey: 'last_success_at',
    header: 'Último éxito',
    cell: ({ row }) => formatDateTime(row.original.last_success_at),
  },
  {
    accessorKey: 'last_attempt_at',
    header: 'Último intento',
    cell: ({ row }) => formatDateTime(row.original.last_attempt_at),
  },
  {
    accessorKey: 'last_error',
    header: 'Último error',
    enableSorting: false,
    cell: ({ row }) =>
      row.original.last_error ? (
        <span className="text-xs text-down">{row.original.last_error}</span>
      ) : (
        <span className="text-ink-muted">—</span>
      ),
  },
]

const issueColumns: Column<Issue>[] = [
  { accessorKey: 'ticker', header: 'Ticker', cell: ({ row }) => row.original.ticker ?? 'global' },
  {
    accessorKey: 'dataset',
    header: 'Dataset',
    cell: ({ row }) => datasetLabel(row.original.dataset),
  },
  {
    accessorKey: 'check',
    header: 'Control',
    cell: ({ row }) => ISSUE_LABELS[row.original.check] ?? row.original.check,
  },
  {
    id: 'details',
    header: 'Detalle',
    enableSorting: false,
    cell: ({ row }) => (
      <code className="text-xs break-all text-ink-2">
        {JSON.stringify(row.original.details).slice(0, 160)}
      </code>
    ),
  },
  {
    accessorKey: 'detected_at',
    header: 'Detectado',
    cell: ({ row }) => formatDateTime(row.original.detected_at),
  },
]

export function DataStatus() {
  const { data, error, isPending } = useDataStatus()
  if (isPending) return <Loading />
  if (error) return <ErrorState error={error} />
  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold">Estado de datos</h1>
      <p className="text-sm text-ink-2">
        Proveedores, frescura por ticker y dataset, y resultados de los controles de calidad. Se
        actualiza cada minuto.
      </p>
      <Card title="Proveedores">
        <DataTable columns={providerColumns} data={data.providers} caption="Proveedores de datos" />
      </Card>
      <Card title="Frescura">
        <DataTable
          columns={datasetColumns}
          data={data.datasets}
          caption="Frescura por dataset"
          empty="Aún no se ha cargado ningún dato"
        />
      </Card>
      <Card title="Controles de calidad sin resolver">
        <DataTable
          columns={issueColumns}
          data={data.issues}
          caption="Problemas de calidad"
          empty="Sin problemas detectados"
        />
      </Card>
    </div>
  )
}
