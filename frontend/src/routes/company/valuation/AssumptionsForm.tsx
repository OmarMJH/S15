import { useId } from 'react'

import type { DcfInput, DcfOut, Valuation } from '../../../api/client'
import { GlossaryLink } from '../../../components/glossary'
import { Segmented } from '../../../components/ui'
import { formatValue } from '../../../lib/format'

type NumberKey = Exclude<keyof DcfInput, 'fcf_base_kind' | 'wacc_override'>

interface FieldSpec {
  key: NumberKey
  label: string
  percent: boolean
  min: number
  max: number
  step: number
  glossary?: string
}

/** Campos del formulario (los porcentajes se escriben en %, la API los recibe en fracción). */
const FIELDS: FieldSpec[] = [
  {
    key: 'growth_high',
    label: 'Crecimiento etapa 1',
    percent: true,
    min: -20,
    max: 40,
    step: 0.5,
    glossary: 'growth_high',
  },
  { key: 'years_high', label: 'Años de la etapa 1', percent: false, min: 0, max: 10, step: 1 },
  { key: 'years_fade', label: 'Años de convergencia', percent: false, min: 0, max: 10, step: 1 },
  {
    key: 'terminal_growth',
    label: 'Crecimiento terminal (g)',
    percent: true,
    min: 0,
    max: 4,
    step: 0.1,
    glossary: 'terminal_growth',
  },
  {
    key: 'risk_free',
    label: 'Tasa libre de riesgo (R_f)',
    percent: true,
    min: 0,
    max: 8,
    step: 0.05,
    glossary: 'risk_free',
  },
  { key: 'beta', label: 'Beta', percent: false, min: 0, max: 3, step: 0.05 },
  {
    key: 'equity_risk_premium',
    label: 'Prima de riesgo de mercado',
    percent: true,
    min: 3,
    max: 8,
    step: 0.1,
    glossary: 'equity_risk_premium',
  },
  {
    key: 'cost_of_debt',
    label: 'Costo de la deuda (Kd)',
    percent: true,
    min: 0,
    max: 15,
    step: 0.1,
    glossary: 'cost_of_debt',
  },
  {
    key: 'tax_rate',
    label: 'Tasa de impuestos',
    percent: true,
    min: 0,
    max: 40,
    step: 0.5,
    glossary: 'tax_rate',
  },
  {
    key: 'ddm_growth',
    label: 'Crecimiento del dividendo (DDM)',
    percent: true,
    min: 0,
    max: 8,
    step: 0.1,
    glossary: 'ddm_growth',
  },
]

/** Valor mostrado: 0.08537 → 8.54 en los porcentajes; dos decimales como máximo. */
function toDisplay(spec: FieldSpec, value: number): number {
  const shown = spec.percent ? value * 100 : value
  return Math.round(shown * 100) / 100
}

function fromDisplay(spec: FieldSpec, text: string): number | null {
  const n = Number(text.replace(',', '.'))
  if (text.trim() === '' || !Number.isFinite(n)) return null
  const clamped = Math.min(spec.max, Math.max(spec.min, n))
  const value = spec.percent ? clamped / 100 : clamped
  return spec.key === 'years_high' || spec.key === 'years_fade' ? Math.round(value) : value
}

function Field({
  spec,
  value,
  note,
  onChange,
}: {
  spec: FieldSpec
  value: number
  note?: string
  onChange: (value: number) => void
}) {
  const id = useId()
  const unit = spec.percent ? ' (%)' : spec.key.startsWith('years') ? ' (años)' : ''
  const shown = toDisplay(spec, value)
  return (
    <div>
      <div className="flex items-end justify-between gap-2">
        <label htmlFor={id} className="text-xs text-ink-2">
          {spec.label}
          {unit}
          {spec.glossary && <GlossaryLink metric={spec.glossary} />}
        </label>
        <input
          id={id}
          type="number"
          inputMode="decimal"
          value={shown}
          min={spec.min}
          max={spec.max}
          step={spec.step}
          onChange={(e) => {
            const v = fromDisplay(spec, e.target.value)
            if (v != null) onChange(v)
          }}
          className="w-20 rounded-md border border-line bg-surface px-2 py-0.5 text-right text-sm text-ink"
        />
      </div>
      <input
        type="range"
        aria-label={`${spec.label} (deslizador)`}
        min={spec.min}
        max={spec.max}
        step={spec.step}
        value={Math.min(spec.max, Math.max(spec.min, shown))}
        onChange={(e) => {
          const v = fromDisplay(spec, e.target.value)
          if (v != null) onChange(v)
        }}
        className="mt-1 w-full accent-[var(--accent)]"
      />
      {note && <p className="text-[11px] leading-snug text-ink-muted">{note}</p>}
    </div>
  )
}

/** Formulario de supuestos con recálculo en vivo (PLAN.md 1.9). */
export function AssumptionsForm({
  valuation,
  value,
  dcf,
  onChange,
  onReset,
}: {
  valuation: Valuation
  value: DcfInput
  dcf: DcfOut
  onChange: (value: DcfInput) => void
  onReset: () => void
}) {
  const manualId = useId()
  const notes = valuation.notes
  const set = (patch: Partial<DcfInput>) => {
    onChange({ ...value, ...patch })
  }
  const base = value.fcf_base_kind === 'ttm' ? valuation.fcf_ttm : valuation.fcf_avg3

  return (
    <div className="space-y-4">
      <div>
        <p className="text-xs text-ink-2">
          FCF base
          <GlossaryLink metric="fcf_base" />
        </p>
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <Segmented<DcfInput['fcf_base_kind']>
            label="FCF base"
            value={value.fcf_base_kind}
            options={[
              { value: 'ttm', label: 'Últimos 12 meses' },
              { value: 'avg3', label: 'Promedio 3 años', disabled: valuation.fcf_avg3 == null },
            ]}
            onChange={(kind) => {
              set({ fcf_base_kind: kind })
            }}
          />
          <span className="text-sm font-medium text-ink">{formatValue(base, 'currency')}</span>
        </div>
      </div>
      <div className="grid gap-x-6 gap-y-3 sm:grid-cols-2">
        {FIELDS.map((spec) => (
          <Field
            key={spec.key}
            spec={spec}
            value={value[spec.key]}
            note={notes[spec.key]}
            onChange={(v) => {
              set({ [spec.key]: v })
            }}
          />
        ))}
      </div>
      <div className="rounded-md bg-surface-2 p-3 text-sm">
        <p className="text-ink">
          WACC {value.wacc_override == null ? 'calculado' : 'manual'}:{' '}
          <strong>{formatValue(dcf.wacc, 'percent')}</strong>
          <GlossaryLink metric="wacc" />
        </p>
        <p className="text-xs text-ink-2">
          Ke = R_f + β × prima = {formatValue(dcf.cost_of_equity, 'percent')} · peso del capital{' '}
          {formatValue(dcf.equity_weight, 'percent')} · Kd después de impuestos{' '}
          {formatValue(value.cost_of_debt * (1 - value.tax_rate), 'percent')}
        </p>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-1.5 text-xs text-ink-2">
            <input
              type="checkbox"
              checked={value.wacc_override != null}
              onChange={(e) => {
                set({ wacc_override: e.target.checked ? Math.round(dcf.wacc * 1000) / 1000 : null })
              }}
            />
            Usar un WACC manual
          </label>
          {value.wacc_override != null && (
            <>
              <label htmlFor={manualId} className="sr-only">
                WACC manual (%)
              </label>
              <input
                id={manualId}
                type="number"
                step={0.1}
                min={1}
                max={30}
                value={Math.round(value.wacc_override * 1e4) / 100}
                onChange={(e) => {
                  const n = Number(e.target.value)
                  if (Number.isFinite(n) && n >= 1 && n <= 30) set({ wacc_override: n / 100 })
                }}
                className="w-20 rounded-md border border-line bg-surface px-2 py-0.5 text-right text-sm text-ink"
              />
              <span className="text-xs text-ink-2">%</span>
            </>
          )}
        </div>
      </div>
      <button
        type="button"
        onClick={onReset}
        className="rounded-md border border-line px-3 py-1 text-xs hover:bg-surface-2"
      >
        Restablecer supuestos
      </button>
    </div>
  )
}
