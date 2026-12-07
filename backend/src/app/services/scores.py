"""Scores de calidad por año fiscal y valor actual (PLAN.md 1.8 y 2.5).

- Por año fiscal: se calculan al normalizar los fundamentales y se guardan en `scores`. La Z de
  Altman de cada año usa el precio al cierre de ese año (Z original) o el capital en libros (Z″).
- Actual: el F-Score y el M-Score de Beneish son los del último año fiscal; la Z se recalcula
  con el último TTM y el precio del día, como los múltiplos de valoración.
"""

from collections import defaultdict
from dataclasses import asdict
from datetime import date
from typing import Any

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.ratios import Values
from app.analytics.scores import AltmanScore, altman_z, beneish, is_manufacturer, piotroski
from app.db.models import Score
from app.db.upsert import upsert
from app.normalization.xbrl import FinancialRow
from app.services.ratios import price_on
from app.services.readers import load_financials, load_prices

PIOTROSKI = "piotroski"
ALTMAN = "altman_z"
BENEISH = "beneish_m"
SCORE_KINDS = (PIOTROSKI, ALTMAN, BENEISH)


def _altman_details(result: AltmanScore) -> dict[str, Any]:
    return {
        "model": result.model,
        "zone": result.zone,
        "components": result.components,
        "na_reason": result.na_reason,
    }


Years = dict[int, tuple[date, dict[str, float]]]


def is_financial_company(sic: str | None) -> bool:
    """Bancos, aseguradoras y bienes raíces/REITs (SIC 6000–6799): ratios que no aplican → N/A."""
    return sic is not None and sic.isdigit() and 6000 <= int(sic) <= 6799


def years_from_rows(rows: list[FinancialRow]) -> Years:
    """{año fiscal: (cierre, valores)} de las filas FY recién normalizadas."""
    years: Years = {}
    for row in rows:
        if row.period_type == "FY":
            years.setdefault(row.fiscal_year, (row.period_end, {}))[1][row.concept] = row.value
    return years


def compute_score_rows(
    instrument_id: int,
    years: Years,
    prices: pd.DataFrame,
    *,
    sic: str | None,
    financial_company: bool,
) -> list[dict[str, Any]]:
    """Filas de `scores` para cada año fiscal."""
    manufacturer = is_manufacturer(sic)
    out: list[dict[str, Any]] = []
    for fy, (end, cur) in sorted(years.items()):
        prev = years[fy - 1][1] if fy - 1 in years else None
        prev2 = years[fy - 2][1] if fy - 2 in years else None
        f_score = piotroski(cur, prev, prev2, financial_company=financial_company)
        out.append(
            {
                "instrument_id": instrument_id,
                "period_end": end,
                "score": PIOTROSKI,
                "fiscal_year": fy,
                "value": f_score.score,
                "details": {
                    "evaluated": f_score.evaluated,
                    "na_reason": f_score.na_reason,
                    "criteria": [asdict(c) for c in f_score.criteria],
                },
            }
        )
        price = price_on(prices, end) if not prices.empty else None
        shares = cur.get("diluted_shares")
        market_cap = price * shares if price is not None and shares is not None else None
        z = altman_z(
            cur,
            market_cap=market_cap,
            manufacturer=manufacturer,
            financial_company=financial_company,
        )
        out.append(
            {
                "instrument_id": instrument_id,
                "period_end": end,
                "score": ALTMAN,
                "fiscal_year": fy,
                "value": z.value,
                "details": _altman_details(z),
            }
        )
        m_score = beneish(cur, prev, financial_company=financial_company)
        out.append(
            {
                "instrument_id": instrument_id,
                "period_end": end,
                "score": BENEISH,
                "fiscal_year": fy,
                "value": m_score.value,
                "details": {
                    "flagged": m_score.flagged,
                    "na_reason": m_score.na_reason,
                    "indices": [asdict(i) for i in m_score.indices],
                },
            }
        )
    return out


def current_altman(
    latest_ttm: Values, *, price: float | None, sic: str | None, financial_company: bool
) -> AltmanScore:
    """Z con el último TTM (EBIT y ventas de 12 meses, último balance) y el precio del día."""
    shares = latest_ttm.get("diluted_shares")
    market_cap = price * shares if price is not None and shares is not None else None
    return altman_z(
        latest_ttm,
        market_cap=market_cap,
        manufacturer=is_manufacturer(sic),
        financial_company=financial_company,
    )


def ensure_scores(session: Session, instrument_id: int, sic: str | None) -> int:
    """Calcula los scores de una empresa con estados financieros guardados a la que le falta
    alguno de los tipos de score.

    Pasa con las empresas que se normalizaron antes de existir la tabla `scores` o el M-Score
    (3.4): se calculan al pedirlos, sin esperar a su siguiente filing. Devuelve cuántas filas
    guardó.
    """
    stored = set(
        session.scalars(select(Score.score).where(Score.instrument_id == instrument_id).distinct())
    )
    if stored >= set(SCORE_KINDS):
        return 0
    table = load_financials(session, instrument_id, "FY")
    years: Years = {p.fiscal_year: (p.period_end, table.at(p.period_end)) for p in table.periods}
    if not years:
        return 0
    rows = compute_score_rows(
        instrument_id,
        years,
        load_prices(session, instrument_id),
        sic=sic,
        financial_company=is_financial_company(sic),
    )
    upsert(session, Score, rows)
    session.commit()
    return len(rows)


def load_scores(session: Session, instrument_id: int) -> dict[str, list[Score]]:
    """Scores guardados por tipo, en orden cronológico."""
    out: dict[str, list[Score]] = defaultdict(list)
    for row in session.scalars(
        select(Score).where(Score.instrument_id == instrument_id).order_by(Score.period_end)
    ):
        out[row.score].append(row)
    return dict(out)
