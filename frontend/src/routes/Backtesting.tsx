import { useMemo, useState } from 'react'
import { useSearchParams } from 'react-router'

import type { FieldDef } from '../api/client'
import { useRunBacktest, useScreenerMeta } from '../api/hooks'
import { BacktestForm } from '../components/backtest/BacktestForm'
import { BacktestResult } from '../components/backtest/BacktestResult'
import { GlossaryLink } from '../components/glossary'
import { Card, Loading } from '../components/ui'
import { initialForm } from '../lib/backtest'

export function Backtesting() {
  const [params] = useSearchParams()
  const [form, setForm] = useState(() => initialForm(params.get('ticker')))
  const run = useRunBacktest()
  const meta = useScreenerMeta()
  const fields = useMemo(
    () =>
      new Map<string, FieldDef>(
        (meta.data?.groups ?? []).flatMap((g) => g.fields.map((f) => [f.key, f] as const)),
      ),
    [meta.data],
  )
  const sent = run.variables
  const sortField = sent?.kind === 'screen' ? (sent.sort?.field ?? null) : null

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold text-ink">
          Backtesting
          <GlossaryLink metric="backtesting" />
        </h1>
        <p className="text-sm text-ink-2">
          Cómo le habría ido a una regla con los datos guardados: la señal sale con el cierre y se
          opera en la apertura siguiente. Los fundamentales son los que se conocían en cada fecha
          (point-in-time). Sirve para descartar ideas, no para prometer rendimientos.
        </p>
      </div>

      <Card>
        <BacktestForm
          form={form}
          onChange={setForm}
          onRun={(body) => {
            run.mutate(body)
          }}
          pending={run.isPending}
        />
      </Card>

      {run.isPending && (
        <Loading
          label={
            sent?.kind === 'screen'
              ? 'Corriendo el backtest… La primera vez con fundamentales calcula el historial point-in-time de cada empresa (unos segundos por empresa).'
              : 'Corriendo el backtest…'
          }
        />
      )}
      {run.error && (
        <div
          role="alert"
          className="rounded-lg border border-down/40 bg-down/5 p-4 text-sm text-ink"
        >
          <strong className="font-semibold">No se pudo correr el backtest.</strong>{' '}
          {run.error.message}
        </div>
      )}
      {run.data && <BacktestResult data={run.data} fields={fields} sortField={sortField} />}
    </div>
  )
}
