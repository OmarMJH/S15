import { useId, useState, type ReactNode } from 'react'

import type { AlertKind, AlertRule, AlertScope } from '../../api/client'
import { useSaveAlertRule } from '../../api/hooks'
import { DEFAULT_DAYS, KIND_LABELS, RSI_DEFAULT, SCOPE_LABELS } from '../../lib/alerts'
import { parseDecimal, plainNumber } from '../../lib/portfolio'
import { Button, Segmented } from '../ui'

const INPUT =
  'mt-1 w-full rounded-md border border-line bg-surface px-2 py-1.5 text-sm text-ink placeholder:text-ink-muted'

const KINDS = (Object.keys(KIND_LABELS) as AlertKind[]).map((value) => ({
  value,
  label: KIND_LABELS[value],
}))

type Side = 'above' | 'below'
type Cross = 'up' | 'down'
type ScoreKind = 'piotroski' | 'altman_zone'

const SIDES: { value: Side; label: string }[] = [
  { value: 'above', label: 'Arriba de' },
  { value: 'below', label: 'Abajo de' },
]
const CROSSES: { value: Cross; label: string }[] = [
  { value: 'up', label: 'Cruce dorado ↑' },
  { value: 'down', label: 'Cruce de la muerte ↓' },
]
const SCORES: { value: ScoreKind; label: string }[] = [
  { value: 'piotroski', label: 'F-Score' },
  { value: 'altman_zone', label: 'Zona Z de Altman' },
]

const HINTS: Record<AlertKind, string> = {
  price: 'Compara el cierre del día. Si después hay un split, el nivel se ajusta solo.',
  sma_cross: 'Avisa el día que la SMA 50 cruza la SMA 200.',
  rsi: '70 suele marcar sobrecompra y 30 sobreventa. Avisa el día que lo cruza.',
  score: 'Avisa cuando cambia el F-Score (con cada 10-K) o la zona de la Z de Altman.',
  earnings: 'Avisa una vez por fecha de reporte; si la mueven, avisa de nuevo.',
}

function Field({
  id,
  label,
  className,
  children,
}: {
  id: string
  label: string
  className?: string
  children: ReactNode
}) {
  return (
    <div className={className}>
      <label htmlFor={id} className="text-xs text-ink-2">
        {label}
      </label>
      {children}
    </div>
  )
}

const text = (v: number | null | undefined) => (v == null ? '' : plainNumber(v))

/** Alta de una alerta, o cambio de la condición de `initial`. */
export function AlertForm({
  initial,
  ticker: presetTicker,
  tickers,
  onDone,
}: {
  initial?: AlertRule
  ticker?: string
  tickers: string[]
  onDone?: () => void
}) {
  const id = useId()
  const save = useSaveAlertRule()
  const [kind, setKind] = useState<AlertKind>(initial?.kind ?? 'price')
  const [scope, setScope] = useState<AlertScope>(initial?.scope ?? 'ticker')
  const [ticker, setTicker] = useState(initial?.ticker ?? presetTicker ?? '')
  const [side, setSide] = useState<Side>(initial?.direction === 'below' ? 'below' : 'above')
  const [cross, setCross] = useState<Cross>(initial?.direction === 'down' ? 'down' : 'up')
  const [level, setLevel] = useState(text(initial?.level))
  const [threshold, setThreshold] = useState(
    initial?.threshold != null ? text(initial.threshold) : RSI_DEFAULT.above,
  )
  const [score, setScore] = useState<ScoreKind>(initial?.score ?? 'piotroski')
  const [days, setDays] = useState(initial?.days != null ? String(initial.days) : DEFAULT_DAYS)
  const [note, setNote] = useState(initial?.note ?? '')
  const [problem, setProblem] = useState<string | null>(null)

  const onlyTicker = kind === 'price'
  const effectiveScope: AlertScope = onlyTicker ? 'ticker' : scope
  const scopes = (Object.keys(SCOPE_LABELS) as AlertScope[]).map((value) => ({
    value,
    label: SCOPE_LABELS[value],
    disabled: onlyTicker && value !== 'ticker',
  }))

  const changeSide = (next: Side) => {
    // El umbral sigue a la dirección mientras sea el habitual.
    if (threshold === RSI_DEFAULT[side]) setThreshold(RSI_DEFAULT[next])
    setSide(next)
  }

  const submit = () => {
    const body = {
      kind,
      scope: effectiveScope,
      ticker: effectiveScope === 'ticker' ? ticker.trim() : null,
      note: note.trim() || null,
    }
    let extra: Record<string, unknown>
    if (kind === 'price') {
      const value = parseDecimal(level)
      if (value == null) {
        setProblem('Escribe el nivel con punto decimal, por ejemplo 1,250.50')
        return
      }
      extra = { direction: side, level: Number(value) }
    } else if (kind === 'sma_cross') extra = { direction: cross }
    else if (kind === 'rsi') {
      const value = parseDecimal(threshold)
      if (value == null) {
        setProblem('Escribe el umbral del RSI, por ejemplo 70')
        return
      }
      extra = { direction: side, threshold: Number(value) }
    } else if (kind === 'score') extra = { score }
    else extra = { days: Number(days) }
    setProblem(null)
    save.mutate(
      { ...body, ...extra, id: initial?.id },
      {
        onSuccess: () => {
          if (initial) {
            onDone?.()
            return
          }
          setLevel('')
          setNote('')
        },
      },
    )
  }

  return (
    <form
      className="space-y-3"
      aria-label={initial ? 'Cambiar alerta' : 'Nueva alerta'}
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      <div className="flex flex-wrap gap-2 overflow-x-auto">
        <Segmented label="Tipo de alerta" value={kind} options={KINDS} onChange={setKind} />
        <Segmented label="Qué revisa" value={effectiveScope} options={scopes} onChange={setScope} />
      </div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {effectiveScope === 'ticker' && (
          <Field id={`${id}-ticker`} label="Ticker">
            <input
              id={`${id}-ticker`}
              required
              maxLength={12}
              autoComplete="off"
              spellCheck={false}
              list={`${id}-tickers`}
              placeholder="AAPL"
              value={ticker}
              onChange={(e) => {
                setTicker(e.target.value.toUpperCase())
              }}
              className={INPUT}
            />
            <datalist id={`${id}-tickers`}>
              {tickers.map((t) => (
                <option key={t} value={t} />
              ))}
            </datalist>
          </Field>
        )}
        {(kind === 'price' || kind === 'rsi') && (
          <div className="col-span-2 flex flex-wrap items-end gap-3 sm:col-span-2">
            <Segmented label="Dirección" value={side} options={SIDES} onChange={changeSide} />
            {kind === 'price' ? (
              <Field id={`${id}-level`} label="Cierre" className="min-w-28 flex-1">
                <input
                  id={`${id}-level`}
                  required
                  inputMode="decimal"
                  placeholder="250.00"
                  value={level}
                  onChange={(e) => {
                    setLevel(e.target.value)
                  }}
                  className={INPUT}
                />
              </Field>
            ) : (
              <Field id={`${id}-threshold`} label="RSI 14" className="min-w-20 flex-1">
                <input
                  id={`${id}-threshold`}
                  required
                  inputMode="decimal"
                  value={threshold}
                  onChange={(e) => {
                    setThreshold(e.target.value)
                  }}
                  className={INPUT}
                />
              </Field>
            )}
          </div>
        )}
        {kind === 'sma_cross' && (
          <div className="col-span-2 flex items-end">
            <Segmented label="Cruce" value={cross} options={CROSSES} onChange={setCross} />
          </div>
        )}
        {kind === 'score' && (
          <div className="col-span-2 flex items-end">
            <Segmented label="Score" value={score} options={SCORES} onChange={setScore} />
          </div>
        )}
        {kind === 'earnings' && (
          <Field id={`${id}-days`} label="Días antes del reporte">
            <input
              id={`${id}-days`}
              required
              type="number"
              min={1}
              max={60}
              value={days}
              onChange={(e) => {
                setDays(e.target.value)
              }}
              className={INPUT}
            />
          </Field>
        )}
        <Field id={`${id}-note`} label="Nota (opcional)" className="col-span-2 sm:col-span-1">
          <input
            id={`${id}-note`}
            maxLength={200}
            placeholder="Se agrega al aviso"
            value={note}
            onChange={(e) => {
              setNote(e.target.value)
            }}
            className={INPUT}
          />
        </Field>
      </div>
      <p className="text-xs text-ink-muted">
        {HINTS[kind]} No avisa de lo que ya se cumple hoy: avisa cuando empiece a cumplirse.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" variant="primary" disabled={save.isPending}>
          {initial ? 'Guardar cambios' : 'Crear alerta'}
        </Button>
        {onDone && <Button onClick={onDone}>Cancelar</Button>}
        <p className="text-xs text-ink-2" aria-live="polite">
          {save.isPending &&
            'Guardando… la primera vez que aparece un ticker se descargan sus datos (unos segundos).'}
          {save.isSuccess &&
            !initial &&
            `Creada: ${save.data.scope_label} · ${save.data.description}.`}
        </p>
        {(problem ?? save.error) && (
          <p role="alert" className="text-xs text-down">
            {problem ?? save.error?.message}
          </p>
        )}
      </div>
    </form>
  )
}
