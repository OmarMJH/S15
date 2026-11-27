"""Rankings relativos dentro de la lista de interés (PLAN.md 1.8 y 1.11)."""

from collections.abc import Mapping


def magic_formula_ranks(
    candidates: Mapping[str, tuple[float, float]],
) -> dict[str, int]:
    """Ranking del Magic Formula de Greenblatt: {ticker: posición, 1 = mejor}.

    `candidates`: {ticker: (earnings yield, retorno sobre capital)} de los tickers que aplican.
    Cada métrica se ordena de mayor a menor (1 = la más alta); la suma de ambas posiciones da el
    orden final. Los empates se rompen con el earnings yield y luego por ticker.
    """
    ey_rank = _ranks({t: v[0] for t, v in candidates.items()})
    roc_rank = _ranks({t: v[1] for t, v in candidates.items()})
    order = sorted(candidates, key=lambda t: (ey_rank[t] + roc_rank[t], ey_rank[t], t))
    return {ticker: i for i, ticker in enumerate(order, start=1)}


def _ranks(values: Mapping[str, float]) -> dict[str, int]:
    """Posición de cada ticker de mayor a menor; los empates comparten la mejor posición."""
    ordered = sorted(values.items(), key=lambda kv: -kv[1])
    out: dict[str, int] = {}
    for i, (ticker, value) in enumerate(ordered, start=1):
        previous = ordered[i - 2] if i > 1 else None
        out[ticker] = out[previous[0]] if previous and previous[1] == value else i
    return out
