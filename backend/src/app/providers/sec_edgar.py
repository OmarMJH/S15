"""SEC EDGAR: catálogo de tickers, filings y hechos XBRL (PLAN.md 3.5).

Sin API key, pero la SEC exige un `User-Agent` con nombre y correo y un máximo de 10
peticiones por segundo; aquí se usan 5/s (PLAN.md 3.8).
"""

from datetime import date
from typing import Any

from pydantic import ValidationError

from app.providers.base import (
    HttpProvider,
    InvalidResponse,
    NotConfigured,
    ProviderError,
    RateLimiter,
)
from app.providers.schemas import (
    CompanyFacts,
    CompanySubmissions,
    FilingRef,
    TickerEntry,
)

TICKERS_URL = "https://www.sec.gov/files/company_tickers_exchange.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"


def _opt_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


class SecEdgarProvider(HttpProvider):
    name = "sec_edgar"

    def __init__(
        self, *, user_agent: str | None, limiter: RateLimiter | None = None, **kwargs: Any
    ):
        headers = (
            {"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"} if user_agent else {}
        )
        super().__init__(limiter=limiter or RateLimiter(rate=5, burst=5), headers=headers, **kwargs)
        self.user_agent = user_agent

    def _require_user_agent(self) -> None:
        if not self.user_agent:
            raise NotConfigured(
                self.name, "falta SEC_USER_AGENT en .env (la SEC exige nombre y correo)"
            )

    def _get(self, endpoint: str, url: str, instrument_id: int | None = None) -> Any:
        self._require_user_agent()
        try:
            return self.get_json(endpoint, url, instrument_id=instrument_id)
        except ProviderError as exc:
            if exc.status == 403:
                raise ProviderError(
                    self.name, "la SEC respondió 403: revisa SEC_USER_AGENT", status=403
                ) from exc
            raise

    def get_ticker_catalog(self) -> list[TickerEntry]:
        """Mapeo ticker ↔ CIK ↔ nombre ↔ exchange (`company_tickers_exchange.json`)."""
        data = self._get("company_tickers_exchange", TICKERS_URL)
        try:
            fields = data["fields"]
            rows = data["data"]
            pos = {name: fields.index(name) for name in ("cik", "name", "ticker", "exchange")}
            return [
                TickerEntry(
                    ticker=str(row[pos["ticker"]]).upper(),
                    cik=int(row[pos["cik"]]),
                    name=str(row[pos["name"]]),
                    exchange=row[pos["exchange"]] or None,
                )
                for row in rows
                if row[pos["ticker"]]
            ]
        except (KeyError, ValueError, TypeError, IndexError, ValidationError) as exc:
            raise InvalidResponse(self.name, f"catálogo de tickers inesperado: {exc}") from exc

    def get_submissions(self, cik: int, *, instrument_id: int | None = None) -> CompanySubmissions:
        data = self._get("submissions", SUBMISSIONS_URL.format(cik=cik), instrument_id)
        try:
            recent = data["filings"]["recent"]
            filings = [
                FilingRef(
                    accession=accn,
                    form=form,
                    filing_date=date.fromisoformat(filed),
                    report_date=_opt_date(report),
                )
                for accn, form, filed, report in zip(
                    recent["accessionNumber"],
                    recent["form"],
                    recent["filingDate"],
                    recent.get("reportDate") or [""] * len(recent["form"]),
                    strict=True,
                )
            ]
            return CompanySubmissions(
                cik=int(data["cik"]),
                name=data["name"],
                tickers=list(data.get("tickers") or []),
                exchanges=[e for e in data.get("exchanges") or [] if e],
                sic=data.get("sic") or None,
                sic_description=data.get("sicDescription") or None,
                fiscal_year_end=data.get("fiscalYearEnd") or None,
                website=data.get("website") or None,
                filings=filings,
            )
        except (KeyError, ValueError, TypeError, ValidationError) as exc:
            raise InvalidResponse(
                self.name, f"submissions inesperado para CIK {cik}: {exc}"
            ) from exc

    def get_company_facts(self, cik: int, *, instrument_id: int | None = None) -> CompanyFacts:
        data = self._get("companyfacts", FACTS_URL.format(cik=cik), instrument_id)
        return parse_company_facts(data, provider=self.name)


def parse_company_facts(data: Any, *, provider: str = "sec_edgar") -> CompanyFacts:
    """Convierte el JSON de `companyfacts` al esquema interno (también para reprocesar crudos)."""
    try:
        facts = {
            taxonomy: {
                tag: {unit: list(values) for unit, values in body.get("units", {}).items()}
                for tag, body in tags.items()
            }
            for taxonomy, tags in (data.get("facts") or {}).items()
        }
        return CompanyFacts.model_validate(
            {"cik": int(data["cik"]), "entity_name": data.get("entityName", ""), "facts": facts}
        )
    except (KeyError, ValueError, TypeError, AttributeError, ValidationError) as exc:
        raise InvalidResponse(provider, f"companyfacts inesperado: {exc}") from exc
