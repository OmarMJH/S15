"""Sector aproximado a partir del código SIC de la SEC.

La SEC solo publica el SIC (ej. 3571, "Electronic Computers"); el screener y el treemap agrupan
por sector (PLAN.md 1.11). Este mapa lleva cada rango SIC a uno de los 11 sectores de los ETFs
SPDR (PLAN.md 1.2). Es una aproximación: el SIC clasifica por actividad y GICS por mercado, así
que algunas empresas caen en otro sector que el habitual (ej. Alphabet, SIC 7370, queda en
Tecnología y no en Comunicaciones; Visa, SIC 7389, en Industrial). Con Finnhub (fase 2.5) se
puede usar la industria del proveedor.

Los rangos se revisan en orden: el primero que contiene el SIC gana, así que los específicos van
antes que los generales.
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
