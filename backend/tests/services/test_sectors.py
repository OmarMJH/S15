import pytest

from app.normalization.sectors import SECTOR_ETFS, sector_for_sic


@pytest.mark.parametrize(
    ("sic", "sector"),
    [
        ("3571", "Tecnología"),  # AAPL
        ("7372", "Tecnología"),  # MSFT
        ("3674", "Tecnología"),  # NVDA
        ("7374", "Tecnología"),  # CRWV
        ("5331", "Consumo básico"),  # WMT
        ("2080", "Consumo básico"),  # KO
        ("2840", "Consumo básico"),  # PG
        ("5961", "Consumo discrecional"),  # AMZN
        ("5812", "Consumo discrecional"),  # MCD
        ("3711", "Consumo discrecional"),  # RIVN
        ("6021", "Financiero"),  # JPM
        ("6324", "Salud"),  # UNH
        ("2834", "Salud"),  # farmacéuticas
        ("6798", "Bienes raíces"),  # REITs
        ("2911", "Energía"),  # XOM
        ("4911", "Servicios públicos"),
        ("4953", "Industrial"),  # residuos
        ("4513", "Industrial"),  # UPS
        ("4813", "Comunicaciones"),
        ("1000", "Materiales"),
    ],
)
def test_sector_por_sic(sic: str, sector: str) -> None:
    assert sector_for_sic(sic) == sector
    assert sector in SECTOR_ETFS


@pytest.mark.parametrize("sic", [None, "", "abc", "9995", "0050"])
def test_sin_sector(sic: str | None) -> None:
    assert sector_for_sic(sic) is None


def test_industria_de_finnhub_antes_que_el_sic() -> None:
    from app.normalization.sectors import industry_label, sector_for

    assert sector_for("Media", "7370") == "Comunicaciones"  # Alphabet
    assert sector_for("Semiconductors", "3559") == "Tecnología"  # ASML
    assert sector_for("Financial Services", "7389") == "Financiero"  # Visa
    # "Retail" mezcla discrecional y básico: decide el SIC.
    assert sector_for("Retail", "5331") == "Consumo básico"  # Walmart
    assert sector_for("Retail", "5961") == "Consumo discrecional"  # Amazon
    assert sector_for(None, "3571") == "Tecnología"
    assert sector_for("Industria nueva", "3571") == "Tecnología"
    assert industry_label("Semiconductors") == "Semiconductores"
    assert industry_label("Industria nueva") == "Industria nueva"
    assert industry_label("N/A") is None
