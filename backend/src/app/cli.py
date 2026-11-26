"""Comandos de mantenimiento: `python -m app.cli <comando>`.

- `renormalize [TICKER ...]`: vuelve a normalizar los fundamentales con las respuestas
  crudas guardadas, sin pedirlas de nuevo a la SEC. Sin tickers, todos los que tengan datos.
  Se usa después de cambiar `concepts.yaml`, `predecessors.yaml` o la normalización.
"""

import argparse
import sys
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.models import CompanyProfile, Instrument
from app.db.session import get_sessionmaker
from app.providers.base import AllProvidersFailed
from app.providers.registry import Providers, get_providers
from app.services.company_data import normalize_symbol
from app.services.fundamentals import NoRawData, renormalize


def renormalize_command(session: Session, providers: Providers, tickers: Sequence[str]) -> int:
    """Devuelve el número de tickers que fallaron."""
    query = select(Instrument).join(CompanyProfile).order_by(Instrument.symbol)
    if tickers:
        query = query.where(Instrument.symbol.in_([normalize_symbol(t) for t in tickers]))
    instruments = session.scalars(query).all()
    missing = sorted({normalize_symbol(t) for t in tickers} - {i.symbol for i in instruments})
    for symbol in missing:
        print(f"{symbol}: sin datos de la SEC; ábrelo primero en la app")
    failures = len(missing)
    for inst in instruments:
        try:
            result = renormalize(session, inst, providers.fundamentals)
            session.commit()
        except (NoRawData, AllProvidersFailed) as exc:
            session.rollback()
            print(f"{inst.symbol}: {exc}")
            failures += 1
            continue
        checks = ", ".join(sorted({i.check for i in result.issues})) or "sin avisos"
        print(f"{inst.symbol}: {result.status}, {result.rows} filas ({checks})")
    return failures


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    renorm = commands.add_parser("renormalize", help="reprocesa fundamentales sin descargar")
    renorm.add_argument("tickers", nargs="*", help="tickers; sin ninguno, todos")
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    with get_sessionmaker()() as session:
        failures = renormalize_command(session, get_providers(), args.tickers)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
