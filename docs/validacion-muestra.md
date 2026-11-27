# Validación de la muestra contra los 10-K

Cierre del spike 0.6 y del criterio de la fase 1 ([PLAN.md](../PLAN.md) 4.3, 5.2–5.4). Las cifras son las que muestra la app, en **millones de USD** salvo el EPS, que está en USD por acción. Las generé el 2026-11-26 con los datos de la SEC guardados en la base.

**Resultado (2026-11-27):** se revisaron a mano contra los 10-K. Todas las cifras de las dos tablas cuadran exactas, incluido el EPS ajustado por splits.

## Cómo verificar

1. Abre el enlace del 10-K (índice del filing en EDGAR) y entra al documento principal.
2. Busca los estados consolidados:
   - **Statements of Operations**: ingresos, utilidad neta y EPS diluido.
   - **Balance Sheets**: activo total y capital contable.
   - **Statements of Cash Flows**: flujo operativo y capex.
3. Compara las cifras de la última columna del año. Deben coincidir **exactas**, salvo el redondeo a la unidad que usa el 10-K (5.4). Marca ☐ → ☑, o anota la diferencia.

La app usa el **filing más reciente** de cada periodo. Si un 10-K posterior reexpresó un año, gana la cifra reexpresada; por eso aquí solo se revisa el último año de cada empresa, que todavía no tiene reexpresiones.

## Último año fiscal

| Empresa | Año fiscal | Ingresos | Utilidad neta | EPS diluido | Flujo operativo | Capex | Activo total | Capital contable | 10-K | ¿Cuadra? |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| AAPL | FY2026 (26-sep-2026) | 478,834 | 132,175 | 8.98 | 145,097 | 9,041 | 404,548 | 112,093 | [0000320193-26-000026](https://www.sec.gov/Archives/edgar/data/320193/000032019326000026/0000320193-26-000026-index.htm) | ☑ |
| MSFT | FY2026 (30-jun-2026) | 331,839 | 133,749 | 17.95 | 182,935 | 115,948 | 758,376 | 442,387 | [0001193125-26-323660](https://www.sec.gov/Archives/edgar/data/789019/000119312526323660/0001193125-26-323660-index.htm) | ☑ |
| NVDA | FY2026 (25-ene-2026) | 215,938 | 120,067 | 4.90 | 102,718 | 6,042 | 206,803 | 157,293 | [0001045810-26-000021](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000021/0001045810-26-000021-index.htm) | ☑ |
| WMT | FY2026 (31-ene-2026) | 713,163 | 21,893 | 2.73 | 41,565 | 26,642 | 284,668 | 99,617 | [0000104169-26-000055](https://www.sec.gov/Archives/edgar/data/104169/000010416926000055/0000104169-26-000055-index.htm) | ☑ |
| AMZN | FY2025 (31-dic-2025) | 716,924 | 77,670 | 7.17 | 139,514 | 131,819 | 818,042 | 411,065 | [0001018724-26-000004](https://www.sec.gov/Archives/edgar/data/1018724/000101872426000004/0001018724-26-000004-index.htm) | ☑ |
| KO | FY2025 (31-dic-2025) | 47,941 | 13,107 | 3.04 | 7,408 | 2,112 | 104,816 | 32,169 | [0001628280-26-010047](https://www.sec.gov/Archives/edgar/data/21344/000162828026010047/0001628280-26-010047-index.htm) | ☑ |
| JPM | FY2025 (31-dic-2025) | 182,447 | 57,048 | 20.02 | -147,782 | N/A | 4,424,900 | 362,438 | [0001628280-26-008131](https://www.sec.gov/Archives/edgar/data/19617/000162828026008131/0001628280-26-008131-index.htm) | ☑ |
| XOM | FY2025 (31-dic-2025) | 332,238 | 28,844 | 6.70 | 51,970 | 28,358 | 448,980 | 259,386 | [0000034088-26-000045](https://www.sec.gov/Archives/edgar/data/34088/000003408826000045/0000034088-26-000045-index.htm) | ☑ |
| MCD | FY2025 (31-dic-2025) | 26,885 | 8,563 | 11.95 | 10,551 | 3,365 | 59,515 | -1,791 | [0000063908-26-000035](https://www.sec.gov/Archives/edgar/data/63908/000006390826000035/0000063908-26-000035-index.htm) | ☑ |
| RIVN | FY2025 (31-dic-2025) | 5,387 | -3,646 | -3.07 | -779 | 1,710 | 14,864 | 4,594 | [0001874178-26-000008](https://www.sec.gov/Archives/edgar/data/1874178/000187417826000008/0001874178-26-000008-index.htm) | ☑ |
| CRWV | FY2025 (31-dic-2025) | 5,131 | -1,167 | -2.81 | 3,058 | 10,309 | 49,302 | 3,335 | [0001769628-26-000104](https://www.sec.gov/Archives/edgar/data/1769628/000176962826000104/0001769628-26-000104-index.htm) | ☑ |

**Qué renglón del 10-K corresponde a cada cifra, donde puede haber duda:**

- **Ingresos:** el total del estado de resultados.
  - WMT: *Total revenues*, que incluye membresías; no *Net sales*.
  - XOM: *Total revenues and other income*.
  - JPM: *Total net revenue*.
- **Capex:** *Purchases of property and equipment* o el renglón equivalente. JPM no lo reporta como tal; para un banco es N/A.
- **Capital contable:** el atribuible a la empresa, sin la participación no controladora. El de MCD es negativo, así que su ROE y su P/B salen N/A.
- **XOM:** el FY2025 está en el 10-K de **Exxon Mobil Corp** (CIK 34088). Desde el 1-jul-2026 la empresa reporta como ExxonMobil Holdings Corp (CIK 2115436).
- **TSM:** reporta 20-F, así que no tiene fundamentales; la ficha muestra precio, gráfica y riesgo.

## EPS histórico ajustado por splits

La SEC no reexpresa los filings viejos. La app divide el EPS de los años anteriores a cada split entre el factor del split, para que la serie sea comparable.

| Empresa | Año fiscal | EPS en el 10-K original | Split posterior | En la app | 10-K original | ¿Cuadra? |
|---|---|---:|---|---:|---|---|
| NVDA | FY2024 (28-ene-2024) | 11.93 | 10:1 (jun-2024) | 1.19 | [0001045810-24-000029](https://www.sec.gov/Archives/edgar/data/1045810/000104581024000029/0001045810-24-000029-index.htm) | ☑ |
| WMT | FY2023 (31-ene-2023) | 4.27 | 3:1 (feb-2024) | 1.42 | [0000104169-23-000020](https://www.sec.gov/Archives/edgar/data/104169/000010416923000020/0000104169-23-000020-index.htm) | ☑ |
| AMZN | FY2021 (31-dic-2021) | 64.81 | 20:1 (jun-2022) | 3.24 | [0001018724-22-000005](https://www.sec.gov/Archives/edgar/data/1018724/000101872422000005/0001018724-22-000005-index.htm) | ☑ |

## Errores de los emisores que la app corrige

| Empresa | Problema en los datos de la SEC | Corrección |
|---|---|---|
| MCD | Desde su 10-K de 2023 reporta las acciones promedio en millones (721.9) con unidad `shares`. La capitalización salía en USD 200 mil. | Si utilidad neta ÷ EPS da 10³ o 10⁶ veces las acciones reportadas, se multiplican. Queda el aviso `escala_acciones_corregida`. |
| KO, NVDA | El mismo error en filings viejos: KO, comparativos de 2017; NVDA, 2008–2010 en miles. | La misma corrección. |
| XOM | Cambió de CIK por una reorganización como holding (8-K12B). El CIK nuevo solo trae dos 10-Q. | Mapa `predecessors.yaml`: se combinan los hechos de ambos CIK y gana el filing más reciente. |
| MSFT | El 10-K de 2018 reexpresó solo el capital de 2016 (ASC 606), y el balance no cuadraba. | Cada balance sale de un solo filing: el último que trae el estado de situación completo. |
| WMT | El tag de ASC 606 es solo *Net sales*. | `Revenues` va primero en la prioridad del mapa. |
| XOM | No reporta acciones diluidas desde 2014 ni utilidad de operación. | Si el EPS básico es igual al diluido, las acciones diluidas son las básicas. EBITDA = utilidad antes de impuestos + intereses + D&A. |
| CRWV | En 2026 etiqueta su deuda corriente y no corriente con tags propios. | Deuda total con el total reportado (`LongTermDebt` o `DebtInstrumentCarryingAmount`). |

**Limitaciones conocidas:**
- **NVDA:** el capex de FY2021 lleva un tag propio de NVIDIA, así que su FCF de ese año sale N/A.
- **CRWV:** en el Q1 y el Q2 de 2025 el balance no cuadra por una partida con tag propio; queda el aviso `balance_no_cuadra`.

## Cómo se repite

Las cifras de esta muestra están congeladas como prueba de regresión en `backend/tests/normalization/test_sample.py`, con fixtures reales recortados en `backend/tests/fixtures/sec/`.

Si se corrige algo:
1. Cambia `concepts.yaml` o la normalización.
2. Corre `make renormalize`, que reprocesa sin llamar a la SEC.
3. Regenera los fixtures con `scripts/build_sec_fixtures.py`.
