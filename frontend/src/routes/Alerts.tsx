import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'

import type { AlertEvent, AlertRule } from '../api/client'
import {
  useAlertEvents,
  useAlertRules,
  useDeleteAlertRule,
  useMarkAlertsRead,
  usePatchAlertRule,
  usePortfolio,
  useTestTelegram,
  useWatchlist,
} from '../api/hooks'
import { AlertForm } from '../components/alerts/AlertForm'
import { GlossaryLink } from '../components/glossary'
import { Button, Card, ErrorState, Loading, Segmented } from '../components/ui'
import { DateText } from '../components/values'
import { KIND_GLOSSARY, KIND_LABELS, metStates } from '../lib/alerts'
import { cx } from '../lib/cx'
import { formatValue } from '../lib/format'

type Filter = 'all' | 'unread'

const FILTERS: { value: Filter; label: string }[] = [
  { value: 'all', label: 'Todos' },
  { value: 'unread', label: 'Sin leer' },
]

function tickerLink(ticker: string) {
  return (
    <Link
      to={`/empresa/${encodeURIComponent(ticker)}/resumen`}
      className="font-medium text-ink underline-offset-2 hover:underline"
    >
      {ticker}
    </Link>
  )
}

function EventRow({ event, onRead }: { event: AlertEvent; onRead: (id: number) => void }) {
  return (
    <li className={cx('flex gap-3 py-2', event.read && 'text-ink-2')}>
      <span
        aria-hidden
        className={cx(
          'mt-1.5 h-2 w-2 shrink-0 rounded-full',
          event.read ? 'bg-transparent' : 'bg-accent',
        )}
      />
      <div className="min-w-0 flex-1 text-sm">
        <p className="text-xs text-ink-muted">
          <DateText iso={event.date} /> · {tickerLink(event.ticker)} · {KIND_LABELS[event.kind]}
          {event.notified && ' · enviado por Telegram'}
          {!event.read && <span className="sr-only"> · sin leer</span>}
        </p>
        <p className={cx(!event.read && 'font-medium text-ink')}>{event.message}</p>
        {event.note && <p className="text-xs text-ink-2">Nota: {event.note}</p>}
      </div>
      {!event.read && (
        <button
          type="button"
          onClick={() => {
            onRead(event.id)
          }}
          aria-label={`Marcar como leído: ${event.message}`}
          className="self-start rounded px-2 py-1 text-xs text-ink-2 hover:bg-surface-2 hover:text-ink"
        >
          Leído
        </button>
      )}
    </li>
  )
}

/** Avisos visibles antes de "Ver todos". */
const INBOX_PREVIEW = 10

function Inbox() {
  const [filter, setFilter] = useState<Filter>('all')
  const [expanded, setExpanded] = useState(false)
  const { data, error, isPending } = useAlertEvents(filter === 'unread')
  const read = useMarkAlertsRead()
  const items = data?.items ?? []
  const shown = expanded ? items : items.slice(0, INBOX_PREVIEW)

  return (
    <Card
      title={
        <>
          Avisos
          {data && data.unread > 0 && (
            <span className="ml-2 rounded-full bg-accent px-1.5 py-0.5 text-[11px] font-semibold text-accent-ink">
              {data.unread} sin leer
            </span>
          )}
        </>
      }
      actions={
        <div className="flex flex-wrap items-center gap-2">
          <Segmented
            label="Avisos a mostrar"
            value={filter}
            options={FILTERS}
            onChange={setFilter}
          />
          <Button
            disabled={!data || data.unread === 0 || read.isPending}
            onClick={() => {
              read.mutate(undefined)
            }}
          >
            Marcar todo como leído
          </Button>
        </div>
      }
    >
      {isPending ? (
        <Loading />
      ) : error ? (
        <ErrorState error={error} />
      ) : data.items.length === 0 ? (
        <p className="py-2 text-sm text-ink-2">
          {filter === 'unread'
            ? 'No hay avisos sin leer.'
            : 'Todavía no hay avisos. Aparecen aquí cuando una regla empieza a cumplirse.'}
        </p>
      ) : (
        <>
          <ul aria-label="Avisos" className="divide-y divide-line">
            {shown.map((event) => (
              <EventRow
                key={event.id}
                event={event}
                onRead={(id) => {
                  read.mutate([id])
                }}
              />
            ))}
          </ul>
          {items.length > INBOX_PREVIEW && (
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <Button
                onClick={() => {
                  setExpanded(!expanded)
                }}
              >
                {expanded ? 'Ver menos' : `Ver todos (${String(items.length)})`}
              </Button>
              {expanded && data.total > items.length && (
                <span className="text-xs text-ink-muted">
                  Se muestran los {items.length} más recientes de {data.total}.
                </span>
              )}
            </div>
          )}
        </>
      )}
    </Card>
  )
}

function RuleStates({ rule }: { rule: AlertRule }) {
  if (rule.states.length === 0) {
    return (
      <p className="text-xs text-ink-muted">
        {rule.active
          ? rule.scope === 'ticker'
            ? 'Sin datos todavía: se revisa con el siguiente cierre.'
            : 'No hay tickers que revisar en este grupo.'
          : 'En pausa: al reanudarla empieza de cero.'}
      </p>
    )
  }
  if (rule.scope === 'ticker') {
    const [state] = rule.states
    return (
      <p className="text-xs text-ink-2">
        {state.met === true && <strong className="font-medium text-ink">Se cumple hoy · </strong>}
        {state.summary}
      </p>
    )
  }
  const met = metStates(rule)
  const shown = met.slice(0, 5)
  return (
    <div className="text-xs text-ink-2">
      <p>
        Revisa {rule.states.length} ticker{rule.states.length === 1 ? '' : 's'}
        {rule.kind !== 'score' &&
          (met.length > 0
            ? `; se cumple hoy en ${String(met.length)}:`
            : '; hoy no se cumple en ninguno.')}
      </p>
      {shown.length > 0 && (
        <ul className="mt-1 space-y-0.5">
          {shown.map((s) => (
            <li key={s.ticker}>
              {tickerLink(s.ticker)} · {s.summary}
            </li>
          ))}
          {met.length > shown.length && <li>y {met.length - shown.length} más</li>}
        </ul>
      )}
    </div>
  )
}

function RuleRow({ rule, tickers }: { rule: AlertRule; tickers: string[] }) {
  const [editing, setEditing] = useState(false)
  const patch = usePatchAlertRule()
  const remove = useDeleteAlertRule()
  const error = patch.error ?? remove.error
  const title = `${rule.scope_label} · ${rule.description}`

  if (editing) {
    return (
      <li className="py-3">
        <AlertForm
          initial={rule}
          tickers={tickers}
          onDone={() => {
            setEditing(false)
          }}
        />
      </li>
    )
  }

  return (
    <li
      className={cx(
        'flex flex-col gap-2 py-3 sm:flex-row sm:items-start sm:gap-3',
        !rule.active && 'opacity-70',
      )}
    >
      <div className="min-w-0 flex-1 space-y-1">
        <p className="text-sm text-ink">
          <span className="mr-1 whitespace-nowrap rounded bg-surface-2 px-1.5 py-0.5 text-xs font-medium text-ink-2">
            {rule.scope === 'ticker' && rule.ticker ? tickerLink(rule.ticker) : rule.scope_label}
          </span>
          {rule.description}
          <GlossaryLink metric={KIND_GLOSSARY[rule.kind]} />
          {!rule.active && <span className="ml-1 text-xs text-ink-muted">(en pausa)</span>}
        </p>
        {rule.level_adjusted != null && (
          <p className="text-xs text-ink-2">
            Ajustada por split: hoy equivale a {formatValue(rule.level_adjusted, 'per_share')}.
          </p>
        )}
        {rule.note && <p className="text-xs text-ink-2">Nota: {rule.note}</p>}
        <RuleStates rule={rule} />
        <p className="text-xs text-ink-muted">
          {rule.last_event ? (
            <>
              Último aviso el <DateText iso={rule.last_event} /> ({rule.events} en total)
            </>
          ) : (
            'Sin avisos todavía'
          )}
        </p>
        {error && (
          <p role="alert" className="text-xs text-down">
            {error.message}
          </p>
        )}
      </div>
      <div className="flex flex-wrap gap-1">
        <Button
          disabled={patch.isPending}
          label={`${rule.active ? 'Pausar' : 'Reanudar'}: ${title}`}
          onClick={() => {
            patch.mutate({ id: rule.id, active: !rule.active })
          }}
        >
          {rule.active ? 'Pausar' : 'Reanudar'}
        </Button>
        <Button
          label={`Cambiar: ${title}`}
          onClick={() => {
            setEditing(true)
          }}
        >
          Cambiar
        </Button>
        <Button
          disabled={remove.isPending}
          label={`Borrar: ${title}`}
          onClick={() => {
            if (!window.confirm(`¿Borrar la alerta «${title}»? Sus avisos se conservan.`)) return
            remove.mutate(rule.id)
          }}
        >
          Borrar
        </Button>
      </div>
    </li>
  )
}

function TelegramCard({ configured }: { configured: boolean }) {
  const test = useTestTelegram()
  return (
    <Card title="Telegram">
      {configured ? (
        <div className="space-y-2 text-sm text-ink-2">
          <p>
            Configurado: los avisos nuevos llegan también a tu chat, en un solo mensaje por
            revisión.
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              disabled={test.isPending}
              onClick={() => {
                test.mutate()
              }}
            >
              Mandar mensaje de prueba
            </Button>
            <p className="text-xs" aria-live="polite">
              {test.isPending && 'Enviando…'}
              {test.data?.ok && 'Enviado: revisa tu chat de Telegram.'}
            </p>
            {(test.data?.error ?? test.error) && (
              <p role="alert" className="text-xs text-down">
                {test.data?.error ?? test.error?.message}
              </p>
            )}
          </div>
        </div>
      ) : (
        <p className="text-sm text-ink-2">
          Sin configurar: los avisos quedan solo aquí. Para recibirlos en el celular, agrega{' '}
          <code className="text-xs">TELEGRAM_BOT_TOKEN</code> y{' '}
          <code className="text-xs">TELEGRAM_CHAT_ID</code> a <code className="text-xs">.env</code>{' '}
          (los pasos están en el README) y reinicia con <code className="text-xs">make up</code>.
        </p>
      )}
    </Card>
  )
}

/** Alertas (PLAN.md 1.15, 3.2): bandeja de avisos, reglas y Telegram. */
export function Alerts() {
  const [params] = useSearchParams()
  const preset = params.get('ticker')?.toUpperCase() ?? undefined
  const rules = useAlertRules()
  const watchlist = useWatchlist()
  const portfolio = usePortfolio()
  const tickers = [
    ...new Set([
      ...(watchlist.data?.items.map((i) => i.ticker) ?? []),
      ...(portfolio.data?.positions.map((p) => p.ticker) ?? []),
    ]),
  ].sort()

  return (
    <div className="space-y-4">
      <header>
        <h1 className="text-xl font-semibold text-ink">
          Alertas
          <GlossaryLink entry="alertas" />
        </h1>
        <p className="text-sm text-ink-2">
          Se revisan con el cierre de cada día, al terminar los jobs del worker (mientras la app
          está encendida). Avisan cuando la condición empieza a cumplirse, no cada día que sigue
          cumpliéndose.
        </p>
      </header>

      <Inbox />

      <Card title="Nueva alerta">
        <AlertForm key={preset ?? ''} ticker={preset} tickers={tickers} />
      </Card>

      <Card title="Reglas">
        {rules.isPending ? (
          <Loading />
        ) : rules.error ? (
          <ErrorState error={rules.error} />
        ) : rules.data.rules.length === 0 ? (
          <p className="text-sm text-ink-2">
            Todavía no tienes alertas. Crea una arriba, o desde la ficha de una empresa.
          </p>
        ) : (
          <ul aria-label="Reglas" className="divide-y divide-line">
            {rules.data.rules.map((rule) => (
              <RuleRow key={rule.id} rule={rule} tickers={tickers} />
            ))}
          </ul>
        )}
      </Card>

      {rules.data && <TelegramCard configured={rules.data.telegram.configured} />}
    </div>
  )
}
