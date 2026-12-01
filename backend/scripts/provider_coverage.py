"""Cobertura real de los proveedores con las keys de `.env` (spike 0.5, PLAN.md 4.2).

Prueba cada endpoint que usa el plan y muestra si responde, cuántos datos trae y su rango de
fechas. Sirve para la revisión trimestral de proveedores (PLAN.md 6.8). Nunca imprime las keys.

    cd backend && uv run python scripts/provider_coverage.py [TICKER ...]
"""

import sys
import time
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import httpx2

from app.core.config import get_settings

FINNHUB = "https://finnhub.io/api/v1"
FRED = "https://api.stlouisfed.org/fred"
FRED_SERIES = [
    "DTB3", "DFF", "FEDFUNDS", "DGS1MO", "DGS3MO", "DGS6MO", "DGS1", "DGS2", "DGS5", "DGS10",
    "DGS30", "T10Y2Y", "CPIAUCSL", "UNRATE", "GDPC1", "VIXCLS", "BAMLH0A0HYM2", "DTWEXBGS",
]  # fmt: skip


def row(*cols: object) -> None:
    print(" | ".join(str(c) for c in cols))


def describe(data: Any) -> str:
    if isinstance(data, list):
        return f"{len(data)} elementos"
    if isinstance(data, dict):
        if not data:
            return "vacío"
        for key in ("data", "result", "earningsCalendar", "ownership"):
            if isinstance(data.get(key), list):
                return f"{len(data[key])} en `{key}`"
        return f"{len(data)} campos"
    return type(data).__name__


def finnhub(client: httpx2.Client, token: str, ticker: str) -> None:
    today = date.today()
    now = today.isoformat()
    month_ago = (today - timedelta(days=30)).isoformat()
    ahead = (today + timedelta(days=90)).isoformat()
    endpoints: list[tuple[str, dict[str, Any]]] = [
        ("/stock/profile2", {"symbol": ticker}),
        ("/stock/peers", {"symbol": ticker}),
        ("/stock/recommendation", {"symbol": ticker}),
        ("/stock/earnings", {"symbol": ticker}),
        ("/stock/price-target", {"symbol": ticker}),
        ("/stock/eps-estimate", {"symbol": ticker, "freq": "quarterly"}),
        ("/stock/revenue-estimate", {"symbol": ticker, "freq": "quarterly"}),
        ("/stock/upgrade-downgrade", {"symbol": ticker}),
        ("/stock/insider-transactions", {"symbol": ticker, "from": month_ago}),
        ("/stock/insider-sentiment", {"symbol": ticker, "from": "2025-01-01"}),
        ("/stock/ownership", {"symbol": ticker, "limit": 5}),
        ("/stock/short-interest", {"symbol": ticker, "from": "2025-01-01", "to": now}),
        ("/stock/dividend", {"symbol": ticker, "from": "2020-01-01", "to": now}),
        ("/stock/metric", {"symbol": ticker, "metric": "all"}),
        ("/stock/financials-reported", {"symbol": ticker, "freq": "annual"}),
        ("/company-news", {"symbol": ticker, "from": month_ago, "to": now}),
        ("/calendar/earnings", {"from": now, "to": ahead, "symbol": ticker}),
        ("/etf/profile", {"symbol": ticker}),
    ]
    for path, params in endpoints:
        started = time.perf_counter()
        response = client.get(f"{FINNHUB}{path}", params={**params, "token": token})
        ms = round((time.perf_counter() - started) * 1000)
        try:
            ok = response.status_code == 200
            detail = describe(response.json()) if ok else response.text[:80]
        except ValueError:
            detail = response.text[:80]
        row("finnhub", ticker, path, response.status_code, f"{ms} ms", detail)
        time.sleep(1.1)  # 60/min en el plan gratuito


def fred(client: httpx2.Client, key: str) -> None:
    for series in FRED_SERIES:
        response = client.get(
            f"{FRED}/series/observations",
            params={"series_id": series, "api_key": key, "file_type": "json"},
        )
        if response.status_code != 200:
            row("fred", series, response.status_code, response.text[:80])
            continue
        obs = [o for o in response.json()["observations"] if o["value"] != "."]
        span = f"{obs[0]['date']} → {obs[-1]['date']}" if obs else "sin datos"
        row("fred", series, 200, f"{len(obs)} obs", span)
        time.sleep(0.6)


def yfinance(ticker: str) -> None:
    import yfinance as yf

    t = yf.Ticker(ticker)
    checks: dict[str, Callable[[], Any]] = {
        "analyst_price_targets": lambda: t.analyst_price_targets,
        "recommendations": lambda: t.recommendations,
        "earnings_estimate": lambda: t.earnings_estimate,
        "revenue_estimate": lambda: t.revenue_estimate,
        "eps_trend": lambda: t.eps_trend,
        "eps_revisions": lambda: t.eps_revisions,
        "earnings_history": lambda: t.earnings_history,
        "earnings_dates": lambda: t.get_earnings_dates(limit=12),
        "calendar": lambda: t.calendar,
        "institutional_holders": lambda: t.institutional_holders,
        "major_holders": lambda: t.major_holders,
        "insider_transactions": lambda: t.insider_transactions,
        "info.short": lambda: {
            k: t.info.get(k)
            for k in ("sharesShort", "shortPercentOfFloat", "shortRatio", "dateShortInterest")
        },
        "info.profile": lambda: {
            k: t.info.get(k) for k in ("sector", "industry", "fullTimeEmployees", "quoteType")
        },
    }
    for name, fn in checks.items():
        try:
            value = fn()
            if hasattr(value, "shape"):
                detail = f"{value.shape[0]} filas" if value.shape[0] else "vacío"
            elif isinstance(value, dict):
                filled = {k: v for k, v in value.items() if v is not None}
                detail = f"{len(filled)}/{len(value)} campos" if value else "vacío"
            else:
                detail = describe(value)
        except Exception as exc:  # el spike reporta cualquier falla
            detail = f"error: {type(exc).__name__}: {str(exc)[:60]}"
        row("yfinance", ticker, name, detail)
        time.sleep(0.5)


def main(tickers: list[str]) -> None:
    settings = get_settings()
    with httpx2.Client(timeout=30) as client:
        if settings.fred_api_key:
            fred(client, settings.fred_api_key)
        else:
            row("fred", "sin FRED_API_KEY")
        for ticker in tickers:
            if settings.finnhub_api_key:
                finnhub(client, settings.finnhub_api_key, ticker)
            else:
                row("finnhub", "sin FINNHUB_API_KEY")
            yfinance(ticker)
    for name, value in (
        ("alpaca", settings.alpaca_api_key_id),
        ("tiingo", settings.tiingo_api_key),
    ):
        if not value:
            row(name, "sin key: no se probó")


if __name__ == "__main__":
    main(sys.argv[1:] or ["AAPL", "ASML", "JPM", "IAU"])
