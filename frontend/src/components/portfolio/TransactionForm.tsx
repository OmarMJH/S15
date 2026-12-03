import { useId, useState, type ReactNode } from 'react'

import type { Transaction, TransactionKind } from '../../api/client'
import { useSaveTransaction } from '../../api/hooks'
import { formatQuantity, formatValue } from '../../lib/format'
import { isTrade, parseDecimal, plainNumber, todayIso, TYPE_LABELS } from '../../lib/portfolio'
import { Button, Segmented } from '../ui'

const TYPES = (Object.keys(TYPE_LABELS) as TransactionKind[]).map((value) => ({
  value,
  label: TYPE_LABELS[value],
}))
const INPUT =
  'mt-1 w-full rounded-md border border-line bg-surface px-2 py-1.5 text-sm text-ink placeholder:text-ink-muted'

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

function describe(t: Transaction): string {
  return isTrade(t.type)
    ? `${TYPE_LABELS[t.type]} de ${formatQuantity(t.quantity)} ${t.ticker ?? ''}`
    : `${TYPE_LABELS[t.type]}${t.ticker ? ` de ${t.ticker}` : ''} por ${formatValue(t.amount, 'per_share')}`
}

/** Alta de una transacción, o corrección de `initial`. `tickers`: sugerencias. */
export function TransactionForm({
  initial,
  tickers,
  onDone,
}: {
  initial?: Transaction
  tickers: string[]
  onDone?: () => void
}) {
  const id = useId()
  const save = useSaveTransaction()
  const [type, setType] = useState<TransactionKind>(initial?.type ?? 'buy')
  const [date, setDate] = useState(initial?.date ?? todayIso())
  const [ticker, setTicker] = useState(initial?.ticker ?? '')
  const [quantity, setQuantity] = useState(text(initial?.quantity))
  const [price, setPrice] = useState(text(initial?.price))
  const [fees, setFees] = useState(initial?.fees ? text(initial.fees) : '')
  const [amount, setAmount] = useState(text(initial?.amount))
  const [notes, setNotes] = useState(initial?.notes ?? '')
  const [problem, setProblem] = useState<string | null>(null)

  const trade = isTrade(type)
  const withTicker = trade || type === 'dividend'
  const gross = Number(parseDecimal(quantity) ?? NaN) * Number(parseDecimal(price) ?? NaN)
  const commission = Number(parseDecimal(fees) ?? 0)
  const total = type === 'sell' ? gross - commission : gross + commission

  const submit = () => {
    const values = trade
      ? { quantity: parseDecimal(quantity), price: parseDecimal(price), fees: parseDecimal(fees) }
      : { amount: parseDecimal(amount) }
    if (Object.values(values).includes(undefined)) {
      setProblem('Escribe los números con punto decimal, por ejemplo 1,234.50')
      return
    }
    setProblem(null)
    save.mutate(
      {
        ...values,
        id: initial?.id,
        fees: ('fees' in values ? values.fees : null) ?? '0',
        type,
        date,
        ticker: withTicker ? ticker.trim() : null,
        notes: notes.trim() || null,
      },
      {
        onSuccess: () => {
          if (initial) {
            onDone?.()
            return
          }
          // Se conservan el tipo y la fecha: lo normal es capturar varias seguidas.
          setTicker('')
          setQuantity('')
          setPrice('')
          setFees('')
          setAmount('')
          setNotes('')
        },
      },
    )
  }

  return (
    <form
      className="space-y-3"
      aria-label={initial ? 'Corregir transacción' : 'Nueva transacción'}
      onSubmit={(e) => {
        e.preventDefault()
        submit()
      }}
    >
      <div className="overflow-x-auto">
        <Segmented label="Tipo de transacción" value={type} options={TYPES} onChange={setType} />
      </div>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        <Field id={`${id}-date`} label="Fecha">
          <input
            id={`${id}-date`}
            type="date"
            required
            max={todayIso()}
            value={date}
            onChange={(e) => {
              setDate(e.target.value)
            }}
            className={INPUT}
          />
        </Field>
        {withTicker && (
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
        {trade ? (
          <>
            <Field id={`${id}-quantity`} label="Cantidad">
              <input
                id={`${id}-quantity`}
                required
                inputMode="decimal"
                placeholder="10"
                value={quantity}
                onChange={(e) => {
                  setQuantity(e.target.value)
                }}
                className={INPUT}
              />
            </Field>
            <Field id={`${id}-price`} label="Precio por acción">
              <input
                id={`${id}-price`}
                required
                inputMode="decimal"
                placeholder="242.21"
                value={price}
                onChange={(e) => {
                  setPrice(e.target.value)
                }}
                className={INPUT}
              />
            </Field>
            <Field id={`${id}-fees`} label="Comisión (opcional)">
              <input
                id={`${id}-fees`}
                inputMode="decimal"
                placeholder="0"
                value={fees}
                onChange={(e) => {
                  setFees(e.target.value)
                }}
                className={INPUT}
              />
            </Field>
          </>
        ) : (
          <Field id={`${id}-amount`} label="Monto">
            <input
              id={`${id}-amount`}
              required
              inputMode="decimal"
              placeholder="1,000"
              value={amount}
              onChange={(e) => {
                setAmount(e.target.value)
              }}
              className={INPUT}
            />
          </Field>
        )}
        <Field id={`${id}-notes`} label="Notas (opcional)">
          <input
            id={`${id}-notes`}
            maxLength={500}
            value={notes}
            onChange={(e) => {
              setNotes(e.target.value)
            }}
            className={INPUT}
          />
        </Field>
      </div>
      <p className="text-xs text-ink-muted">
        {trade &&
          'Captura la cantidad y el precio de ese día: los splits posteriores se ajustan solos.'}
        {type === 'dividend' &&
          'Los dividendos se calculan solos. Regístralo únicamente para corregir el monto (por ejemplo, después de impuestos): reemplaza al calculado.'}
        {trade && Number.isFinite(total) && (
          <span className="text-ink-2">
            {' '}
            {type === 'sell' ? 'Recibes' : 'Pagas'} {formatValue(total, 'per_share')}.
          </span>
        )}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" variant="primary" disabled={save.isPending}>
          {initial ? 'Guardar cambios' : 'Agregar'}
        </Button>
        {onDone && <Button onClick={onDone}>Cancelar</Button>}
        <p className="text-xs text-ink-2" aria-live="polite">
          {save.isPending &&
            'Guardando… la primera vez que aparece un ticker se descargan sus precios (unos segundos).'}
          {save.isSuccess && `Guardada: ${describe(save.data)}.`}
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
