"""Sector de una empresa: industria de Finnhub o, si no la hay o es ambigua, código SIC.

El screener, el treemap y la comparación con el ETF sectorial agrupan por los 11 sectores de los
ETFs SPDR (PLAN.md 1.2 y 1.11).

1. **Industria de Finnhub** (`finnhubIndustry`, entrada 2.5): se parece a GICS, así que Alphabet
   (Media) queda en Comunicaciones, Visa (Financial Services) en Financiero y ASML
   (Semiconductors) en Tecnología. Algunas industrias mezclan sectores: "Retail" junta a Amazon
   (consumo discrecional) con Walmart y Costco (consumo básico). Para esas se usa el SIC.
2. **SIC de la SEC** (ej. 3571, "Electronic Computers"): cada rango va a un sector. Es una
   aproximación (el SIC clasifica por actividad y GICS por mercado): Alphabet (7370) cae en
   Tecnología y Visa (7389) en Industrial.

Los rangos SIC se revisan en orden: el primero que contiene el SIC gana, así que los específicos
van antes que los generales.
"""

from typing import Final

TECNOLOGIA = "Tecnología"
COMUNICACIONES = "Comunicaciones"
DISCRECIONAL = "Consumo discrecional"
BASICO = "Consumo básico"
SALUD = "Salud"
FINANCIERO = "Financiero"
BIENES_RAICES = "Bienes raíces"
ENERGIA = "Energía"
INDUSTRIAL = "Industrial"
MATERIALES = "Materiales"
SERVICIOS_PUBLICOS = "Servicios públicos"

# Sector → ETF sectorial de SPDR (PLAN.md 1.2).
SECTOR_ETFS: Final[dict[str, str]] = {
    TECNOLOGIA: "XLK",
    COMUNICACIONES: "XLC",
    DISCRECIONAL: "XLY",
    BASICO: "XLP",
    SALUD: "XLV",
    FINANCIERO: "XLF",
    BIENES_RAICES: "XLRE",
    ENERGIA: "XLE",
    INDUSTRIAL: "XLI",
    MATERIALES: "XLB",
    SERVICIOS_PUBLICOS: "XLU",
}

_RANGES: Final[list[tuple[int, int, str]]] = [
    # Específicos dentro de divisiones grandes
    (6324, 6324, SALUD),  # planes de salud (UnitedHealth)
    (6798, 6798, BIENES_RAICES),  # REITs
    (8731, 8731, SALUD),  # investigación biológica comercial
    (2830, 2836, SALUD),  # farmacéuticas y biotecnología
    (2840, 2844, BASICO),  # jabones, detergentes y cosméticos
    (3011, 3011, DISCRECIONAL),  # llantas
    (3410, 3412, MATERIALES),  # envases metálicos
    (3533, 3533, ENERGIA),  # maquinaria para petróleo y gas
    (3570, 3579, TECNOLOGIA),  # computadoras y periféricos
    (3630, 3639, DISCRECIONAL),  # electrodomésticos
    (3651, 3652, DISCRECIONAL),  # audio y video para el hogar
    (3661, 3679, TECNOLOGIA),  # equipo de comunicaciones, semiconductores y componentes
    (3711, 3716, DISCRECIONAL),  # vehículos y autopartes
    (3751, 3751, DISCRECIONAL),  # motocicletas y bicicletas
    (3790, 3799, DISCRECIONAL),  # remolques y vehículos recreativos
    (3820, 3829, TECNOLOGIA),  # instrumentos de medición y prueba
    (3841, 3851, SALUD),  # instrumental médico
    (3861, 3861, TECNOLOGIA),  # equipo fotográfico y de impresión
    (3873, 3873, DISCRECIONAL),  # relojes
    (3910, 3915, DISCRECIONAL),  # joyería
    (3940, 3949, DISCRECIONAL),  # juguetes y artículos deportivos
    (1220, 1241, ENERGIA),  # carbón
    (1520, 1531, DISCRECIONAL),  # constructoras de vivienda
    (4610, 4619, ENERGIA),  # ductos
    (4950, 4959, INDUSTRIAL),  # recolección de residuos
    (5045, 5045, TECNOLOGIA),  # mayoristas de computadoras
    (5047, 5047, SALUD),  # mayoristas de equipo médico
    (5122, 5122, SALUD),  # mayoristas de medicinas
    (5140, 5149, BASICO),  # mayoristas de abarrotes
    (5171, 5172, ENERGIA),  # mayoristas de petrolíferos
    (5180, 5182, BASICO),  # mayoristas de bebidas
    (5331, 5331, BASICO),  # tiendas de variedades (Walmart, Costco)
    (5400, 5499, BASICO),  # supermercados
    (5912, 5912, BASICO),  # farmacias
    (7310, 7319, COMUNICACIONES),  # publicidad
    (7500, 7549, INDUSTRIAL),  # renta y servicio de autos
    (7810, 7849, COMUNICACIONES),  # cine y video
    # Divisiones generales
    (100, 999, BASICO),  # agricultura
    (1000, 1099, MATERIALES),  # minería metálica
    (1300, 1399, ENERGIA),  # petróleo y gas
    (1400, 1499, MATERIALES),  # minerales no metálicos
    (1500, 1799, INDUSTRIAL),  # construcción
    (2000, 2199, BASICO),  # alimentos, bebidas y tabaco
    (2200, 2399, DISCRECIONAL),  # textiles y ropa
    (2400, 2499, MATERIALES),  # madera
    (2500, 2599, DISCRECIONAL),  # muebles
    (2600, 2699, MATERIALES),  # papel
    (2700, 2799, COMUNICACIONES),  # editoriales e impresión
    (2800, 2899, MATERIALES),  # químicos
    (2900, 2999, ENERGIA),  # refinación de petróleo
    (3000, 3099, MATERIALES),  # hule y plásticos
    (3100, 3199, DISCRECIONAL),  # cuero y calzado
    (3200, 3399, MATERIALES),  # vidrio, cemento y metales básicos
    (3400, 3999, INDUSTRIAL),  # productos metálicos, maquinaria y equipo
    (4000, 4799, INDUSTRIAL),  # transporte
    (4800, 4899, COMUNICACIONES),  # telecomunicaciones y medios
    (4900, 4999, SERVICIOS_PUBLICOS),  # electricidad, gas y agua
    (5000, 5199, INDUSTRIAL),  # distribuidores mayoristas
    (5200, 5999, DISCRECIONAL),  # comercio minorista y restaurantes
    (6000, 6499, FINANCIERO),  # bancos, crédito, casas de bolsa y seguros
    (6500, 6599, BIENES_RAICES),  # bienes raíces
    (6700, 6799, FINANCIERO),  # tenedoras y fondos
    (7000, 7299, DISCRECIONAL),  # hoteles y servicios personales
    (7370, 7379, TECNOLOGIA),  # software y servicios de cómputo
    (7300, 7399, INDUSTRIAL),  # servicios a empresas
    (7900, 7999, DISCRECIONAL),  # entretenimiento y recreación
    (8000, 8099, SALUD),  # servicios de salud
    (8200, 8299, DISCRECIONAL),  # educación
    (8700, 8799, INDUSTRIAL),  # ingeniería y consultoría
]


def sector_for_sic(sic: str | None) -> str | None:
    """Sector del SIC, o `None` si no hay SIC o no cae en ningún rango."""
    if sic is None or not sic.strip().isdigit():
        return None
    code = int(sic)
    for low, high, sector in _RANGES:
        if low <= code <= high:
            return sector
    return None


# Industria de Finnhub → (nombre en español, sector). Sector `None` = industria que mezcla
# sectores: decide el SIC. Muestra de 90 empresas en el spike 0.5 (PLAN.md Anexo A).
FINNHUB_INDUSTRIES: Final[dict[str, tuple[str, str | None]]] = {
    "Aerospace & Defense": ("Aeroespacial y defensa", INDUSTRIAL),
    "Airlines": ("Aerolíneas", INDUSTRIAL),
    "Auto Components": ("Autopartes", DISCRECIONAL),
    "Automobiles": ("Automotriz", DISCRECIONAL),
    "Banking": ("Banca", FINANCIERO),
    "Beverages": ("Bebidas", BASICO),
    "Biotechnology": ("Biotecnología", SALUD),
    "Building": ("Construcción y productos para construcción", None),
    "Chemicals": ("Químicos", MATERIALES),
    "Commercial Services & Supplies": ("Servicios comerciales", INDUSTRIAL),
    "Communications": ("Equipo de comunicaciones", TECNOLOGIA),
    "Construction": ("Construcción e ingeniería", INDUSTRIAL),
    "Consumer products": ("Productos de consumo", None),
    "Distributors": ("Distribuidores", DISCRECIONAL),
    "Diversified Consumer Services": ("Servicios al consumidor", DISCRECIONAL),
    "Electrical Equipment": ("Equipo eléctrico", INDUSTRIAL),
    "Energy": ("Energía", ENERGIA),
    "Financial Services": ("Servicios financieros", FINANCIERO),
    "Food Products": ("Alimentos", BASICO),
    "Health Care": ("Servicios y equipo de salud", SALUD),
    "Hotels, Restaurants & Leisure": ("Hoteles, restaurantes y ocio", DISCRECIONAL),
    "Industrial Conglomerates": ("Conglomerados industriales", INDUSTRIAL),
    "Insurance": ("Seguros", FINANCIERO),
    "Leisure Products": ("Productos de ocio", DISCRECIONAL),
    "Life Sciences Tools & Services": ("Herramientas para ciencias de la vida", SALUD),
    "Logistics & Transportation": ("Logística y transporte", INDUSTRIAL),
    "Machinery": ("Maquinaria", INDUSTRIAL),
    "Marine": ("Transporte marítimo", INDUSTRIAL),
    "Media": ("Medios e internet", COMUNICACIONES),
    "Metals & Mining": ("Metales y minería", MATERIALES),
    "Packaging": ("Envases", MATERIALES),
    "Paper & Forest": ("Papel y productos forestales", MATERIALES),
    "Pharmaceuticals": ("Farmacéuticas", SALUD),
    "Professional Services": ("Servicios profesionales", INDUSTRIAL),
    "Real Estate": ("Bienes raíces", BIENES_RAICES),
    "Retail": ("Comercio minorista", None),
    "Road & Rail": ("Transporte terrestre", INDUSTRIAL),
    "Semiconductors": ("Semiconductores", TECNOLOGIA),
    "Technology": ("Tecnología", TECNOLOGIA),
    "Telecommunication": ("Telecomunicaciones", COMUNICACIONES),
    "Textiles, Apparel & Luxury Goods": ("Ropa, calzado y lujo", DISCRECIONAL),
    "Tobacco": ("Tabaco", BASICO),
    "Trading Companies & Distributors": ("Distribuidores industriales", INDUSTRIAL),
    "Transportation Infrastructure": ("Infraestructura de transporte", INDUSTRIAL),
    "Utilities": ("Servicios públicos", SERVICIOS_PUBLICOS),
}


def industry_label(industry: str | None) -> str | None:
    """Nombre en español de la industria de Finnhub (o el original si no está en el mapa)."""
    if not industry or industry == "N/A":
        return None
    known = FINNHUB_INDUSTRIES.get(industry)
    return known[0] if known else industry


def sector_for(industry: str | None, sic: str | None) -> str | None:
    """Sector por la industria de Finnhub; si no la hay o es ambigua, por el SIC."""
    known = FINNHUB_INDUSTRIES.get(industry or "")
    if known is not None and known[1] is not None:
        return known[1]
    return sector_for_sic(sic)
