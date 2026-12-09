# Plan de desarrollo — Plataforma de análisis de acciones

> Documento vivo: se amplía sección por sección.
> Última actualización: 2026-12-07

## Índice

| # | Sección | Estado |
|---|---------|--------|
| 0 | Contexto y decisiones tomadas | Cerrada v1 |
| 1 | Análisis, métricas, datos y visualización | **Cerrada v1** |
| 2 | Arquitectura técnica (backend, frontend, base de datos, infraestructura) | **Cerrada v1** |
| 3 | Modelo de datos y pipeline de ingesta | **Cerrada v1** |
| 4 | Fases, entregables y roadmap | **Cerrada v1** |
| 5 | Pruebas y validación de cálculos | **Cerrada v1** |
| 6 | Despliegue y operación | **Cerrada v1** |

---

## 0. Contexto y decisiones tomadas

- **Objetivo:** herramienta para analizar acciones que combine análisis técnico, fundamental, valoración, riesgo y sentimiento.
- **Mercado:** acciones de EUA (NYSE / NASDAQ). Otros mercados, como la BMV, quedan fuera de alcance por ahora.
- **Datos:** fuentes públicas o con plan gratuito en la primera etapa (ver Anexo A).
- **Frecuencia:** datos de cierre diario (EOD). La lista de interés, además, toma el precio del momento durante la sesión (cada hora por omisión; ver M1 en 4.5.2). Sin tiempo real ni streaming.
- **Idioma de la interfaz:** español.
- **Fuera de alcance:** métricas propias para bancos, aseguradoras y REITs; fundamentales de emisores extranjeros que reportan 20-F (IFRS); exportación de reportes a PDF o Excel.
- **Uso:** apoyo a la toma de decisiones. La herramienta no ejecuta operaciones.
- **Usuarios:** un solo usuario (uso personal). No hace falta gestión de cuentas ni permisos.
- **Lista de interés:** el usuario marca los tickers que le interesan. Esa lista es el universo del screener y de la actualización diaria automática; no se carga el S&P 500 completo. Cualquier otro ticker se consulta bajo demanda.
- **Suscripción de pago:** opcional y a futuro. Se arranca con fuentes gratuitas, pero el diseño debe permitir agregar un proveedor de pago (ej. FMP Starter, ~US$29/mes) sin rehacer nada. Por eso los proveedores de datos se manejan como piezas intercambiables. Las métricas cuyos datos solo da un proveedor de pago se muestran como "N/A" mientras no haya uno activo.

---

## 1. Análisis, métricas, datos y visualización

### 1.1 Mapa de módulos

| Módulo | Pregunta que responde | Fase |
|--------|----------------------|------|
| **A. Resumen de empresa** | ¿Qué es la empresa y cómo está hoy? | MVP |
| **B. Análisis técnico** | ¿Qué dicen el precio, la tendencia y el momentum? | MVP |
| **C. Estados financieros** | ¿Cómo han evolucionado ingresos, utilidades y caja? | MVP |
| **D. Ratios fundamentales** | ¿Es rentable, sana y eficiente? ¿Está cara o barata? | MVP |
| **E. Riesgo y rendimiento** | ¿Cuánto ha rendido y con cuánto riesgo? | MVP |
| **F. Scores de calidad** | ¿Mejora o empeora su calidad? ¿Tiene riesgo de quiebra? | Fase 2 |
| **G. Valoración intrínseca** | ¿Cuánto vale realmente la acción? | Fase 2 |
| **H. Comparativa con pares** | ¿Es mejor o peor que su industria? | Fase 2 |
| **I. Lista de interés y screener** | ¿Cuáles de mis empresas de interés cumplen mis criterios? | Fase 2 |
| **J. Sentimiento y flujos** | ¿Qué opinan analistas, insiders e institucionales? | Fase 2 |
| **K. Eventos** | ¿Qué viene (earnings, dividendos)? | Fase 2 |
| **L. Macro y mercado** | ¿En qué entorno económico y de mercado estamos? | Fase 2 |
| **M. Portafolio** | ¿Cómo van mis posiciones? | Fase 3 |
| **N. Alertas** | Avísame cuando pase X. | Fase 3 |
| **O. Backtesting** | ¿Habría funcionado esta estrategia? | Fase 3 |

### 1.2 Convenciones de cálculo (reglas que aplican a todos los módulos)

| Regla | Definición |
|-------|-----------|
| **TTM** (últimos 12 meses) | Partidas de flujo (ingresos, utilidad, FCF): suma de los últimos 4 trimestres. Partidas de balance (activos, deuda, capital): último trimestre reportado. |
| **Q4 derivado** | La SEC reporta el 4º trimestre dentro del 10-K anual. Para partidas de flujo, `Q4 = Año fiscal − (Q1 + Q2 + Q3)`. |
| **Promedios** | ROE, ROA y las rotaciones usan el promedio del periodo: `(saldo inicial + saldo final) / 2`. |
| **Precios** | Precio ajustado por splits y dividendos para rendimientos e indicadores técnicos. Precio ajustado solo por splits para múltiplos históricos (en la misma base que el EPS). |
| **Acciones** | Se usan acciones diluidas para todo valor por acción. |
| **Anualización** | 252 días hábiles por año. |
| **Tasa libre de riesgo** | T-bill a 3 meses (FRED `DTB3`) para Sharpe y Sortino; Treasury a 10 años (`DGS10`) para CAPM y DCF. |
| **Benchmark** | S&P 500 (`SPY`). Sectores: ETFs SPDR `XLK, XLF, XLV, XLE, XLI, XLY, XLP, XLU, XLB, XLRE, XLC`. |
| **Normalización XBRL** | El mismo concepto aparece con distintos tags según la empresa. Ingresos, por ejemplo: `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`, `SalesRevenueNet`. Se necesita un mapeo de tags a concepto estándar, con prioridad y respaldo. |
| **Reexpresiones** | Para mostrar datos se usa el valor más reciente reportado para cada periodo. Para backtesting se usa el valor *point-in-time*, es decir, el conocido en la fecha de publicación del filing. |
| **Trazabilidad** | Cada valor muestra su fecha de corte y su fuente (ej. "Último 10-Q: Q3 FY2026, publicado 2026-10-30"). |
| **No aplica** | Las métricas sin sentido se marcan "N/A" con su motivo, por ejemplo "P/E N/A (EPS < 0)". Bancos, aseguradoras y REITs no tienen métricas propias; sus ratios que no aplican (EBITDA, inventarios) se muestran como N/A. |

---

### 1.3 Módulo A — Resumen de empresa

| Elemento | Contenido | Datos | Visualización |
|----------|-----------|-------|---------------|
| Encabezado | Nombre, ticker, exchange, sector/industria, precio, cambio del día ($ y %) | Perfil (D6), precio (D1) | Valores directos |
| Lista de interés | Agregar o quitar el ticker de la lista | D16 | Botón con estado (en lista / fuera) |
| Precio reciente | Precio con selector de rango 1M · 6M · YTD · 1A · 5A · Máx | D1 | Gráfica de línea o área |
| KPIs clave | Market cap, EV, P/E TTM, EV/EBITDA, dividend yield, beta, volumen promedio | D1, D4, D5 | Tarjetas KPI (valor + contexto: percentil histórico o comparación con el sector) |
| Rango 52 semanas | Mínimo / máximo y posición del precio actual | D1 | Barra de rango con marcador |
| Señales resumidas | Tendencia técnica, F-Score, Z-Score, valoración vs. su historia | Módulos B, D, F | Insignias de estado (alcista/bajista, zona) |
| Próximos eventos | Fecha de earnings, ex-dividendo | D9 | Valor directo |
| Descripción | Negocio, sede, empleados, sitio web | D6 | Texto |

Wireframe de referencia:

```
┌─────────────────────────────────────────────────────────────────────────┐
│ TICKER · Nombre de la empresa · NASDAQ · Sector / Industria  $000.00 +x%│
├─────────────────────────────────────────────────────────────────────────┤
│ [Resumen] [Gráfica] [Financieros] [Ratios] [Valoración] [Riesgo] [Pares]│
├────────────────────────────────────────────┬────────────────────────────┤
│  Precio (línea)     1M 6M YTD 1A 5A Máx    │ Market cap    EV           │
│                                            │ P/E TTM       EV/EBITDA    │
│                                            │ Div. yield    Beta         │
│                                            │ Rango 52s  ├────●───┤      │
├────────────────────────────────────────────┴────────────────────────────┤
│ Señales: [Tendencia ▲] [RSI neutral] [F-Score 7/9] [Altman Z: segura]   │
│ Próximos eventos: Earnings dd-mmm · Ex-dividendo dd-mmm                 │
├─────────────────────────────────────────────────────────────────────────┤
│ Descripción del negocio · sede · empleados · sitio web                  │
└─────────────────────────────────────────────────────────────────────────┘
```

---

### 1.4 Módulo B — Análisis técnico

| Indicador | Categoría | Definición (parámetros por defecto) | Lectura típica | Visualización |
|-----------|-----------|-------------------------------------|----------------|---------------|
| SMA 20 / 50 / 200 | Tendencia | Media simple del cierre de *n* días | Precio > SMA200 indica tendencia alcista. Cruce SMA50/SMA200: *golden cross* / *death cross* | Superpuesto a las velas |
| EMA 12 / 26 | Tendencia | Media exponencial, `α = 2 / (n + 1)` | Reacciona más rápido que la SMA | Superpuesto |
| MACD (12, 26, 9) | Momentum | `MACD = EMA12 − EMA26`; `Señal = EMA9(MACD)`; `Histograma = MACD − Señal` | Cruces MACD/señal, divergencias con el precio | Subpanel: 2 líneas + histograma |
| RSI (14) | Momentum | `RSI = 100 − 100 / (1 + RS)`, `RS = ganancia prom. / pérdida prom.` (suavizado de Wilder) | > 70 sobrecompra, < 30 sobreventa | Subpanel con bandas 30/70 |
| Estocástico (14, 3) | Momentum | `%K = (C − mín14) / (máx14 − mín14) × 100`; `%D = SMA3(%K)` | > 80 / < 20 | Subpanel |
| ADX (14) | Fuerza de tendencia | Calculado a partir de +DI / −DI | ADX > 25 tendencia fuerte; < 20 sin tendencia | Subpanel |
| Bandas de Bollinger (20, 2) | Volatilidad | `SMA20 ± 2σ(20)` | Toques de banda; *squeeze* (bandas estrechas) | Superpuesto |
| ATR (14) | Volatilidad | Promedio del rango verdadero `máx(H−L, abs(H−C₋₁), abs(L−C₋₁))` | Tamaño de stops y posiciones | Subpanel o valor directo |
| Volumen y volumen relativo | Volumen | `RVOL = Volumen / promedio de 20 días` | RVOL > 1.5: actividad inusual | Barras bajo las velas |
| OBV | Volumen | Acumulado: +volumen si el cierre sube, −volumen si baja | Divergencia con el precio | Subpanel |
| Máx / mín 52 semanas | Niveles | Distancia % del precio actual | Cercanía a máximos o mínimos | Valor + línea horizontal |
| Fuerza relativa | Comparativo | `Precio_acción / Precio_benchmark` (base 100) vs SPY y su ETF sectorial | Pendiente > 0: lo supera | Línea |
| Soportes/resistencias, Fibonacci *(fase 2)* | Niveles | Pivotes; retrocesos de 23.6 / 38.2 / 50 / 61.8 % | Zonas de reacción | Líneas horizontales |

**Datos:** OHLCV diario ajustado (D1). Para que la SMA200 tenga suficiente historial previo se necesita al menos 1 año; lo ideal son más de 10. Las velas semanales y mensuales se agregan a partir del diario.

**Visualización:**
- Gráfica principal de velas (alternable a línea o área), con indicadores superpuestos que se activan y desactivan, zoom/pan y un *crosshair* con tooltip OHLCV.
- Subpaneles sincronizados en el eje X (volumen, RSI, MACD, etc.), también activables.
- Selector de rango (1M … Máx) y de intervalo (diario / semanal / mensual).
- Marcadores de eventos sobre la gráfica: earnings, dividendos, splits y compras/ventas de insiders.
- Tabla "Resumen de señales" con indicador, valor actual, señal (alcista / bajista / neutral) y un conteo agregado.

---

### 1.5 Módulo C — Estados financieros

| Estado | Partidas principales |
|--------|----------------------|
| Estado de resultados | Ingresos, costo de ventas, utilidad bruta, I+D, SG&A, utilidad operativa (EBIT), D&A, `EBITDA = EBIT + D&A`, gasto por intereses, impuestos, utilidad neta, EPS básico y diluido, acciones diluidas promedio |
| Balance general | Efectivo e inversiones de corto plazo, cuentas por cobrar, inventarios, activo circulante, PP&E, goodwill e intangibles, activo total; cuentas por pagar, pasivo circulante, deuda de corto y largo plazo, pasivo total; capital contable, utilidades retenidas |
| Flujo de efectivo | Flujo operativo (CFO), CapEx, `FCF = CFO − CapEx`, adquisiciones, dividendos pagados, recompras, emisión/pago de deuda, compensación en acciones (SBC) |

**Datos:** SEC EDGAR `companyfacts` de los 10-K y 10-Q (D4, D5), con 10+ años de historia. Respaldo: FMP.

**Visualización:**
- Tabla tipo hoja de cálculo: filas = partidas, columnas = periodos (10 años o 12–20 trimestres). Cambio Anual / Trimestral / TTM, columnas de % YoY y CAGR, y vista *common-size* (% de ingresos o % de activos).
- Barras por periodo para ingresos, utilidad neta y FCF. Los márgenes van en una gráfica separada (sin doble eje Y).
- Barras apiladas de uso del FCF: dividendos, recompras, CapEx y adquisiciones.
- Exportación a CSV.

---

### 1.6 Módulo D — Ratios fundamentales

**Visualización común a todos los ratios:** tabla agrupada por categoría con valor actual, *sparkline* de 10 años, percentil contra su propia historia y, en fase 2, la mediana del sector. Al hacer clic en un ratio se abre su serie histórica: una línea con su media y una banda de ±1σ.

#### Valoración (requiere precio + fundamentales)

| Métrica | Fórmula |
|---------|---------|
| P/E (TTM) | `Precio / EPS diluido TTM` |
| Forward P/E | `Precio / EPS estimado de los próximos 12 meses` *(requiere estimados de analistas, D8: yfinance gratis o un proveedor de pago)* |
| PEG | `P/E / crecimiento anual esperado del EPS (%)` |
| P/B | `Market cap / Capital contable` |
| P/S | `Market cap / Ingresos TTM` |
| P/FCF | `Market cap / FCF TTM` |
| Enterprise Value (EV) | `Market cap + Deuda total − Efectivo e inv. CP (+ interés minoritario + preferentes)` |
| EV/EBITDA, EV/EBIT, EV/Ventas | `EV / métrica TTM` |
| Earnings yield | `EBIT / EV` |
| FCF yield | `FCF TTM / Market cap` |
| Dividend yield | `Dividendos por acción de los últimos 12 meses / Precio` |

#### Rentabilidad

| Métrica | Fórmula |
|---------|---------|
| Margen bruto | `Utilidad bruta / Ingresos` |
| Margen operativo | `EBIT / Ingresos` |
| Margen EBITDA | `EBITDA / Ingresos` |
| Margen neto | `Utilidad neta / Ingresos` |
| Margen FCF | `FCF / Ingresos` |
| ROE | `Utilidad neta / Capital contable promedio` |
| ROA | `Utilidad neta / Activo total promedio` |
| ROIC | `NOPAT / Capital invertido`, con `NOPAT = EBIT × (1 − tasa efectiva)` y `Capital invertido = Deuda + Capital contable − Efectivo` |

#### Crecimiento

| Métrica | Fórmula |
|---------|---------|
| Crecimiento YoY | `(Valor_t / Valor_{t−1}) − 1`. En trimestres, contra el mismo trimestre del año anterior |
| CAGR 3 / 5 / 10 años | `(Valor_final / Valor_inicial)^(1/n) − 1` |
| Se aplica a | Ingresos, EPS, FCF, dividendo por acción, valor en libros por acción |
| Dilución / recompras | Cambio % anual en acciones diluidas |

#### Liquidez

| Métrica | Fórmula |
|---------|---------|
| Razón circulante | `Activo circulante / Pasivo circulante` |
| Prueba ácida | `(Efectivo + Inv. CP + Cuentas por cobrar) / Pasivo circulante` |
| Razón de efectivo | `(Efectivo + Inv. CP) / Pasivo circulante` |

#### Solvencia y apalancamiento

| Métrica | Fórmula |
|---------|---------|
| Deuda / Capital | `Deuda total / Capital contable` |
| Deuda / Activos | `Deuda total / Activo total` |
| Deuda neta / EBITDA | `(Deuda total − Efectivo) / EBITDA TTM` |
| Cobertura de intereses | `EBIT / Gasto por intereses` |

#### Eficiencia

| Métrica | Fórmula |
|---------|---------|
| Rotación de activos | `Ingresos / Activo total promedio` |
| Rotación de inventario y DIO | `Costo de ventas / Inventario promedio`; `DIO = 365 / rotación` |
| DSO | `Cuentas por cobrar / Ingresos × 365` |
| DPO | `Cuentas por pagar / Costo de ventas × 365` |
| Ciclo de conversión de efectivo | `DIO + DSO − DPO` |

#### Retorno al accionista y calidad de utilidades

| Métrica | Fórmula |
|---------|---------|
| Payout | `Dividendos / Utilidad neta` |
| FCF payout | `Dividendos / FCF` |
| Buyback yield | `Recompras netas de 12 meses / Market cap` |
| Shareholder yield | `Dividend yield + Buyback yield` |
| Conversión de caja | `CFO / Utilidad neta` (> 1 es sano) |
| Ratio de accruals | `(Utilidad neta − CFO) / Activo total promedio` |
| SBC / Ingresos | Peso de la compensación en acciones |

---

### 1.7 Módulo E — Riesgo y rendimiento

| Métrica | Definición |
|---------|-----------|
| Rendimientos por periodo | 1D, 1S, 1M, 3M, 6M, YTD, 1A, 3A, 5A, 10A, tanto de precio como total (con dividendos) |
| CAGR | `(P_final / P_inicial)^(1/años) − 1` |
| Volatilidad anualizada | `σ(rendimientos diarios) × √252` |
| Beta | `Cov(r_acción, r_mercado) / Var(r_mercado)` vs. S&P 500 (2–5 años semanal, o 1 año diario) |
| Alfa de Jensen | `R − [R_f + β × (R_m − R_f)]` |
| Sharpe | `(R − R_f) / σ` (anualizado) |
| Sortino | `(R − R_f) / σ_bajista` (solo rendimientos negativos) |
| Máximo drawdown | `mín_t (P_t / máx_{s≤t} P_s − 1)`, más duración y tiempo de recuperación |
| VaR 95 % (1 día, histórico) | Percentil 5 de los rendimientos diarios |
| CVaR 95 % | Promedio de los rendimientos ≤ VaR |
| Correlación | Contra el S&P 500, su sector y otras acciones de la lista de interés |

**Datos:** precios ajustados de la acción y de los benchmarks (D1, D3) y la tasa libre de riesgo (D14).

**Visualización:**
- Tarjetas KPI con volatilidad, beta, Sharpe, máximo drawdown y VaR.
- Tabla de rendimientos por periodo de la acción, el S&P 500 y el sector, con color según el signo.
- Línea de rendimiento acumulado en base 100 contra los benchmarks.
- Área de drawdown (*underwater chart*).
- Histograma de rendimientos diarios con el VaR marcado.
- Líneas móviles (63 y 252 días) de volatilidad, beta y Sharpe.
- Heatmap de rendimientos mensuales (año × mes).

---

### 1.8 Módulo F — Scores de calidad *(fase 2)*

#### Piotroski F-Score (0–9 puntos, 1 por criterio cumplido)

| # | Grupo | Criterio |
|---|-------|---------|
| 1 | Rentabilidad | ROA > 0 (utilidad neta / activo total al inicio del año) |
| 2 | Rentabilidad | Flujo operativo (CFO) > 0 |
| 3 | Rentabilidad | ROA mayor que el del año anterior |
| 4 | Rentabilidad | CFO > utilidad neta (calidad de utilidades) |
| 5 | Apalancamiento / liquidez | Deuda de largo plazo / activo promedio menor que el año anterior |
| 6 | Apalancamiento / liquidez | Razón circulante mayor que el año anterior |
| 7 | Apalancamiento / liquidez | No emitió acciones comunes nuevas en el año |
| 8 | Eficiencia | Margen bruto mayor que el año anterior |
| 9 | Eficiencia | Rotación de activos mayor que el año anterior |

Lectura: 8–9 es fuerte y 0–2 es débil.
Visualización: número grande, checklist ✓/✗ con el valor de cada criterio y barras con el score histórico por año.

#### Altman Z-Score (riesgo de quiebra)

- **Original (manufactureras públicas):** `Z = 1.2·X1 + 1.4·X2 + 3.3·X3 + 0.6·X4 + 1.0·X5`
  - X1 = capital de trabajo / activo total · X2 = utilidades retenidas / activo total · X3 = EBIT / activo total · X4 = valor de mercado del capital / pasivo total · X5 = ventas / activo total
  - Zonas: **> 2.99 segura**, 1.81–2.99 gris, **< 1.81 peligro**
- **Z″ (no manufactureras):** `Z″ = 6.56·X1 + 3.26·X2 + 6.72·X3 + 1.05·X4`, con X4 = capital contable en libros / pasivo total
  - Zonas: > 2.6 segura, 1.1–2.6 gris, < 1.1 peligro
- No aplica a bancos ni aseguradoras.

Visualización: valor, barra de zonas con un marcador y la serie histórica.

#### Otros

- **Magic Formula (Greenblatt):** ranking por `EBIT / EV` + ranking por `EBIT / (capital de trabajo neto + activos fijos netos)`. Se usa como preset del screener y excluye financieras y utilities.
- **Beneish M-Score** *(hecho, 3.4)*: modelo de 8 variables (Beneish, 1999) para detectar manipulación de utilidades: M = −4.84 + 0.920·DSRI + 0.528·GMI + 0.404·AQI + 0.892·SGI + 0.115·DEPI − 0.172·SGAI + 4.679·TATA − 0.327·LVGI. M > −1.78 es señal de alerta para revisar los estados, no una prueba. Se calcula con el último año fiscal contra el anterior y se muestra en Ratios junto al F-Score y la Z, con cada índice contra los promedios del estudio (empresas típicas y manipuladoras) y la historia por año. También es columna y filtro de la lista. Decisiones en 4.5.1.

---

### 1.9 Módulo G — Valoración intrínseca *(fase 2)*

#### DCF (flujo libre de caja a la firma)

1. **FCF base:** TTM o un promedio normalizado.
2. **Proyección** de 5–10 años con crecimiento por etapas (ej. alto 5 años, luego convergencia).
3. **Valor terminal (Gordon):** `VT = FCF_n × (1 + g) / (WACC − g)`, con `g` menor o igual al crecimiento nominal de largo plazo (~2–3 %).
4. **Valor presente:** `EV = Σ FCF_t / (1 + WACC)^t + VT / (1 + WACC)^n`
5. **Valor por acción:** `(EV − Deuda neta) / Acciones diluidas`
6. **Margen de seguridad:** `(Valor intrínseco − Precio) / Valor intrínseco`

Supuestos:
- `WACC = E/(D+E) · Ke + D/(D+E) · Kd · (1 − t)`
- `Ke = R_f + β × Prima de riesgo de mercado` (CAPM). R_f = `DGS10` (FRED). La prima es configurable (referencia: Damodaran, ~4.5–5.5 %).
- `Kd = Gasto por intereses / Deuda promedio`

#### Métodos complementarios

| Método | Cálculo | Aplica a |
|--------|---------|----------|
| DCF inverso | Crecimiento de FCF implícito en el precio actual | Todas con FCF > 0 |
| Múltiplos históricos | P/E, EV/EBITDA y P/FCF actuales vs. su media/mediana de 5 y 10 años, y el precio implícito si volvieran a la media | Todas |
| Comparables | Mediana de múltiplos de pares × métrica de la empresa, como rango de valor | Todas (requiere H) |
| Graham Number | `√(22.5 × EPS × Valor en libros por acción)` | EPS y valor en libros > 0 |
| DDM (Gordon) | `P = D₁ / (Ke − g)` | Pagadoras de dividendos estables |

**Visualización:**
- Formulario de supuestos editable (sliders y campos) con valores precargados y recálculo en vivo.
- KPI de resultado: valor intrínseco vs. precio y upside/downside %.
- Tabla de flujos proyectados por año.
- Heatmap de sensibilidad WACC × g.
- Barras de FCF histórico + proyectado, con la parte proyectada diferenciada visualmente.
- ***Football field***: barras horizontales con el rango de valor de cada método y una línea con el precio actual.
- Guardar escenarios de supuestos (D16).

---

### 1.10 Módulo H — Comparativa con pares *(fase 2)*

- **Definición de pares:** misma industria (SIC de la SEC o industria de Finnhub/yfinance) y tamaño similar, editable manualmente.
- **Métricas:** las de los módulos D, E y F para la empresa y sus pares, más la mediana del grupo y el percentil de la empresa en cada métrica.
- **Datos de los pares:** se descargan bajo demanda y se guardan en caché. No necesitan estar en la lista de interés.

**Visualización:**
- Tabla comparativa ordenable, con formato condicional por percentil.
- Dispersión de valoración vs. calidad o crecimiento (ej. EV/EBITDA vs. crecimiento de ingresos; P/E vs. ROE). Tamaño del punto = market cap; la empresa analizada va resaltada.
- Barras de percentil por categoría (valoración, rentabilidad, crecimiento, salud).
- Rendimiento relativo en base 100 de la empresa, sus pares y el ETF sectorial.
- **Comparador libre:** 2–5 tickers lado a lado.

---

### 1.11 Módulo I — Lista de interés y screener *(fase 2)*

#### Lista de interés

- El usuario agrega o quita tickers desde la ficha de empresa o desde la propia lista.
- **Tamaño esperado:** decenas de tickers (referencia: hasta ~100). El límite real se valida en la sección 3 contra los límites de las APIs.
- **Opcional:** etiquetas o grupos dentro de la lista (ej. "dividendos", "tecnología", "en vigilancia").
- **Actualización:** los tickers de la lista se actualizan solos cada día (precios, señales y métricas; fundamentales cuando hay un filing nuevo). Con el mercado abierto, su precio y las métricas que dependen de él se recalculan con la cotización del momento cada hora, o al intervalo que se elija (M1, 4.5.2). Lo que está fuera de la lista se consulta bajo demanda.

#### Screener (sobre la lista de interés)

- **Universo:** únicamente los tickers de la lista de interés.
- **Filtros:** rango mín/máx sobre cualquier métrica precalculada, sector/industria, market cap, señales técnicas (precio > SMA200, RSI < 30, golden cross reciente), scores (F-Score ≥ 7, zona Z) y etiquetas.
- **Presets:**
  - **Value:** P/E y P/B bajos, F-Score ≥ 7
  - **Quality:** ROIC > 15 %, márgenes estables, deuda neta/EBITDA < 2
  - **Growth:** CAGR de ingresos a 3 años > 15 %
  - **Dividendos:** yield > 3 %, payout < 70 %, dividendo creciente
  - **Magic Formula** (ranking relativo dentro de la lista)
  - **Momentum:** rendimiento a 6–12 meses alto, precio > SMA200
- **Visualización:** tabla ordenable con columnas configurables (precio, cambio, sparkline y las métricas elegidas), exportación a CSV, filtros guardados y vista de mapa (*treemap* por sector, tamaño = market cap, color = rendimiento del periodo).
- **Implicación técnica:** solo se precalculan métricas para la lista de interés, así que no hace falta la descarga bulk de la SEC. Alcanza con peticiones por ticker. Ejemplo: 100 tickers × ~5 endpoints de Finnhub ≈ 500 peticiones, unos 9 minutos al límite de 60/min. Se detalla en la sección 3.

---

### 1.12 Módulo J — Sentimiento y flujos *(fase 2)*

| Análisis | Datos | Fuente candidata | Visualización |
|----------|-------|------------------|---------------|
| Recomendaciones de analistas (strong buy → strong sell) | Conteos mensuales | Finnhub | Barras apiladas por mes |
| Precio objetivo | Mín / promedio / máx vs. precio actual | yfinance (en Finnhub es de pago) | Barra de rango con marcador del precio |
| Sorpresas de EPS | Real vs. estimado, últimos 4–8 trimestres | Finnhub (da 4; la historia se acumula) | Puntos real vs. estimado + % de sorpresa |
| Estimados | EPS e ingresos del próximo trimestre y año, revisiones | yfinance (en Finnhub es de pago) | Tabla + tendencia de revisiones |
| Insiders (Formulario 4) | Fecha, persona, cargo, tipo, acciones, precio, valor | Finnhub | Tabla + barras de compra/venta neta por mes + marcadores en la gráfica de precio |
| Institucionales (13F) | % en manos institucionales, principales tenedores (trimestral, ~45 días de rezago) | yfinance (en Finnhub es de pago) | KPI + tabla de top holders con su cambio trimestral |
| Short interest | % del float, días para cubrir (FINRA, quincenal) | yfinance (en Finnhub es de pago) | KPI + línea histórica |
| Noticias | Titular, fuente, fecha, enlace; tono de cada titular (3.4) | Finnhub; modelo de lenguaje local | Lista cronológica con el tono de cada titular, índice de 7 y 30 días y barras de titulares por día según su tono |

Fuentes confirmadas en el spike 0.5 (Anexo A).

---

### 1.13 Módulo K — Eventos *(fase 2)*

- **Contenido:** próxima fecha de reporte, fechas ex-dividendo y de pago, splits, historial de dividendos (DPS por año y su crecimiento) y fechas de filings.
- **Visualización:** tarjeta "Próximos eventos", línea de tiempo, marcadores sobre la gráfica de precio y barras de DPS por año.
- **Fuentes:** calendario de Finnhub, yfinance (dividendos y splits), SEC `submissions` (filings).

---

### 1.14 Módulo L — Macro y mercado *(fase 2)*

| Indicador | Serie FRED | Visualización |
|-----------|-----------|---------------|
| Tasa de fondos federales | `DFF` (diaria) / `FEDFUNDS` (mensual) | KPI + línea |
| Treasury a 2 y 10 años | `DGS2`, `DGS10` | KPI + línea |
| Pendiente de la curva 10A − 2A | `T10Y2Y` | Línea con el 0 marcado (inversión) |
| Curva de rendimientos | `DGS1MO`, `DGS3MO`, `DGS6MO`, `DGS1`, `DGS2`, `DGS5`, `DGS10`, `DGS30` | Línea por vencimiento: hoy vs. hace 1 año |
| Inflación (CPI, YoY) | `CPIAUCSL` | Línea |
| Desempleo | `UNRATE` | Línea |
| PIB real | `GDPC1` | Barras de crecimiento trimestral |
| Volatilidad (VIX) | `VIXCLS` | KPI + línea |
| Spread high yield | `BAMLH0A0HYM2` | Línea |
| Índice dólar amplio | `DTWEXBGS` | Línea |

Mercado (calculado con precios):
- Índices/ETFs `SPY, QQQ, DIA, IWM`: KPIs con su cambio.
- Rendimiento por sector (11 ETFs SPDR): barras horizontales ordenadas o heatmap sector × periodo (1D, 1S, 1M, YTD).
- Ganadoras y perdedoras del día dentro de la lista de interés: tabla.
- Descartado: amplitud de mercado (% del S&P 500 sobre su SMA200), porque requiere precios de todo el índice.

---

### 1.15 Módulos M, N, O *(fase 3; N y O con alcance preliminar)*

- **Portafolio** *(hecho, 3.1)*: transacciones (compras, ventas, depósitos, retiros y correcciones de dividendos, a mano o por CSV) y todo lo que se calcula de ellas: posiciones a costo promedio, efectivo, ganancia realizada y no realizada, rendimiento ponderado por tiempo contra SPY y por dinero, asignación por sector y posición (barras), riesgo (volatilidad, Sharpe, Sortino, beta, alfa, drawdown, VaR, correlación) e ingresos por dividendos. Decisiones en 4.5.1. Fuera del 3.1: optimización (frontera eficiente).
- **Alertas** *(hecho, 3.2)*: el cierre cruza un nivel (ajustado por splits), cruce de la SMA 50 y la SMA 200, RSI 14 cruza un umbral, cambia el F-Score o la zona Z de Altman, y reporte de resultados próximo. Cada regla revisa un ticker, la lista de interés, el portafolio o ambos. Avisos en una bandeja de la app y, opcional, por Telegram. Decisiones en 4.5.1.
- **Backtesting** *(hecho, 3.3)*: cruce de medias en un ticker (contra comprar y mantener y SPY) y screener periódico con rebalanceo en partes iguales sobre la lista de interés o hasta 40 tickers (contra el universo igual ponderado y SPY). Muestra la curva de capital, el drawdown, CAGR, volatilidad, Sharpe, máximo drawdown, % de aciertos, exposición, la tabla de operaciones y quién entró en cada rebalanceo. Los fundamentales son *point-in-time* (los del último filing presentado antes de cada fecha, con sus cifras originales). Decisiones en 4.5.1.
  - ⚠️ Si se limita a la lista de interés, los resultados tienen sesgo de selección: la lista se eligió hoy, sabiendo qué empresas salieron bien. El resultado lo avisa, junto con el sesgo de supervivencia.

---

### 1.16 Catálogo de datos requeridos

| ID | Dataset | Contenido | Granularidad | Historia | Actualización | Fuente principal | Respaldo | Módulos |
|----|---------|-----------|--------------|----------|---------------|------------------|----------|---------|
| D1 | Precios | OHLCV + cierre ajustado; cotización del momento de la lista (M1, 4.5.2) | Diario; intradía solo la última cotización | 10+ años (mín. 2) | Diaria, al cierre; la lista, cada hora con el mercado abierto | yfinance | Alpaca / Tiingo | A B E G H I L |
| D2 | Dividendos y splits | Fecha ex, monto, factor | Evento | Completa | Diaria | yfinance | Tiingo / Massive | B C E K |
| D3 | Benchmarks y sectores | SPY, QQQ, DIA, IWM, 11 ETFs SPDR | Diario | 10+ años | Diaria | Igual que D1 | — | B E H L |
| D4 | Estados financieros | Resultados, balance, flujo (XBRL us-gaap) + fecha de publicación | Trimestral y anual | 10+ años | Al publicarse 10-Q/10-K | SEC EDGAR `companyfacts` (API + bulk) | FMP | C D F G I |
| D5 | Acciones en circulación | Básicas y diluidas | Trimestral | 10+ años | Igual que D4 | SEC (dei / us-gaap) | yfinance | D G |
| D6 | Perfil de empresa | Nombre, CIK, ticker, exchange, SIC, sector, industria, descripción, empleados | Estático | — | Semanal | SEC `submissions` + `company_tickers.json` | yfinance / Finnhub | A H I |
| D7 | Pares | Lista de tickers | Estático | — | Mensual | Finnhub | Código SIC (SEC) | H |
| D8 | Analistas | Recomendaciones, precios objetivo, estimados, sorpresas | Mensual / trimestral | 2+ años | Semanal | Finnhub | yfinance; FMP de pago (opcional, para estimados) | D J |
| D9 | Calendario | Earnings, ex-dividendo | Evento | Próximos 3 meses + historial | Diaria | Finnhub | yfinance | A K |
| D10 | Insiders | Formulario 4 | Evento | 2+ años | Diaria | Finnhub / SEC | — | J |
| D11 | Institucionales | 13F | Trimestral | 2+ años | Trimestral | SEC / yfinance | — | J |
| D12 | Short interest | % del float, días para cubrir | Quincenal | 1+ año | Quincenal | yfinance | FINRA | J |
| D13 | Noticias | Titular, fuente, fecha, URL, resumen | Evento | 30 días | Varias veces al día | Finnhub | Alpha Vantage | J |
| D14 | Macro | Series FRED de 1.14 + `DTB3` | Diaria / mensual / trimestral | 20+ años | Diaria | FRED | — | E G L |
| D15 | Catálogo de tickers | Mapeo ticker ↔ CIK ↔ nombre (para la búsqueda y para consultar la SEC) | Lista | — | Semanal | SEC `company_tickers.json` | Finnhub | A I |
| D16 | Datos del usuario | Lista de interés (y etiquetas), filtros guardados, escenarios DCF, portafolio, alertas | — | — | — | Propios | — | G I M N |

**Alcance de la actualización automática:** lo marcado como diario o semanal aplica solo a los tickers de la lista de interés, a las posiciones abiertas del portafolio y a los tickers con alguna alerta activa (3.2), más los benchmarks (D3) y la macro (D14). Cualquier otro ticker se descarga bajo demanda y se guarda en caché.

---

### 1.17 Catálogo de componentes visuales

| Componente | Cuándo usarlo | Módulos |
|------------|---------------|---------|
| **Tarjeta KPI** | Un valor clave + cambio + contexto (percentil histórico o vs. sector) | A D E G L |
| **Velas con superpuestos y subpaneles** | Análisis de precio | B |
| **Línea de serie de tiempo** | Evolución: ratios con banda media ±1σ, macro, rendimiento en base 100 | D E G H L |
| **Barras por periodo** | Magnitudes por año o trimestre | C K |
| **Barras apiladas** | Composición (uso del FCF, recomendaciones) | C J |
| **Barras horizontales ordenadas** | Ranking entre entidades (sectores, pares) | H L |
| **Área de drawdown** | Caídas desde máximos | E |
| **Histograma** | Distribución de rendimientos | E |
| **Heatmap** | Matrices: sensibilidad DCF, correlaciones, rendimientos mensuales, sectores × periodo | E G H L |
| **Dispersión (scatter)** | Relación entre 2 métricas en un grupo de pares | H |
| **Barra de rango** | Un valor dentro de un rango (52 semanas, precio objetivo, zonas del Z-Score) | A F J |
| **Football field** | Rangos de valor por método | G |
| **Checklist de criterios** | Scores compuestos (Piotroski) | F |
| **Tabla financiera** | Estados financieros con periodos en columnas | C |
| **Tabla de datos** | Ordenable, filtrable y exportable | D H I J |
| **Treemap** | Mapa de mercado (tamaño = market cap, color = rendimiento) | I L M |
| **Formulario de supuestos** | Inputs editables con recálculo en vivo | G O |
| **Insignias de estado** | Señales resumidas (alcista/bajista, zona) | A B F |
| **Sparkline** | Tendencia en miniatura dentro de tablas | D I |

**Reglas de presentación:**
- Números abreviados (`1.2 B`, `350 M`), porcentajes con 1 decimal, múltiplos con sufijo `x` (`15.3x`), moneda USD. `B` = miles de millones (convención del mercado de EUA). Como en español "billón" es 10¹², el tooltip muestra la cifra completa.
- Verde/rojo para positivo/negativo, siempre acompañado de signo o flecha, nunca solo color (accesibilidad).
- Tooltip con la fecha de corte y la fuente de cada valor.
- Sin gráficas de pastel ni doble eje Y: se usan barras y gráficas pequeñas lado a lado (*small multiples*).
- Modo claro y oscuro.

---

### 1.18 Vistas de la aplicación

| Vista | Contenido | Fase |
|-------|-----------|------|
| **Dashboard de mercado** | Módulo L + resumen de la lista de interés (ganadoras/perdedoras, próximos eventos) | Fase 2 |
| **Ficha de empresa** | Pestañas: Resumen (A) · Gráfica (B) · Financieros (C) · Ratios (D, F) · Valoración (G) · Riesgo (E) · Pares (H) · Analistas e insiders (J, K) | MVP (A–E), después el resto |
| **Lista de interés / Screener** | Módulo I | Fase 2 |
| **Comparador** | 2–5 tickers lado a lado (H) | Fase 2 |
| **Portafolio** | Módulo M: Posiciones · Análisis · Dividendos · Transacciones | Fase 3 (hecho, 3.1) |
| **Estado de datos** | Última actualización por fuente y ticker, errores de los jobs, uso de cuota de cada API (ver 2.11) | MVP |
| **Glosario** | Qué mide cada dato y cómo se calcula, con búsqueda; cada métrica de la ficha enlaza a su entrada | MVP |
| **Backtesting** | Módulo O: cruce de medias o screener con rebalanceo, contra SPY y comprar y mantener o el universo igual ponderado | Fase 3 (hecho, 3.3) |

---

### 1.19 Priorización preliminar

El detalle por entregable, con dependencias y criterios de terminado, está en la sección 4.

| Fase | Alcance funcional | Datos necesarios |
|------|-------------------|------------------|
| **MVP** | Ficha de empresa con A, B (SMA/EMA, RSI, MACD, Bollinger, volumen), C, D y E. Búsqueda por ticker; los datos se descargan bajo demanda y se guardan en caché | D1, D2, D3, D4, D5, D6, D15, D14 (solo tasa libre de riesgo) |
| **Fase 2** | F, G, H, I, J, K, L; lista de interés con actualización diaria; dashboard de mercado y comparador | + D7–D13, D14 completo, D16 (lista de interés, filtros, escenarios DCF) |
| **Fase 3** | M, N, O; sentimiento de noticias con NLP; Beneish M-Score | + D16 (portafolio, alertas), datos point-in-time |

---

### 1.20 Decisiones de alcance (2026-11-21)

| Pregunta | Decisión |
|----------|----------|
| Universo del screener | Solo la lista de interés (ver 1.11) |
| Usuarios | Un solo usuario |
| Plan de pago para estimados | Opción abierta; el diseño debe soportarlo (ver sección 0) |
| Frecuencia de datos | Cierre diario (EOD). Desde 2026-12-07, la lista de interés también se cotiza durante la sesión (M1, 4.5.2) |
| Métricas para bancos y REITs | No se agregan; los ratios que no aplican se muestran como N/A |
| Exportar la ficha a PDF o Excel | No |
| Idioma de la interfaz | Español |

Sin preguntas abiertas en esta sección.

---

## 2. Arquitectura técnica

### 2.1 Condiciones de diseño

- **Un solo usuario:** basta con correr la app de forma local o privada, sin gestión de cuentas.
- **Proveedores intercambiables:** se debe poder sumar uno de pago sin rediseño.
- **Actualización:** un job diario actualiza solo la lista de interés y las posiciones abiertas del portafolio; el resto de los tickers se consulta bajo demanda con caché.
- **Datos de cierre diario** (más una cotización periódica de la lista, 4.5.2): no hacen falta streaming, websockets ni colas de mensajes.
- **Volumen pequeño:** ~100 tickers × 20 años de precios diarios ≈ 500 mil filas, más algunos millones de hechos XBRL. Cabe de sobra en una sola base de datos, sin infraestructura distribuida.

### 2.2 Stack propuesto

| Capa | Tecnología | Por qué |
|------|-----------|---------|
| Lenguaje del backend | **Python** | Es donde está el ecosistema de datos financieros (pandas, NumPy, yfinance, clientes de SEC y FRED). Un solo lenguaje para ingesta, cálculo y API. |
| API | **FastAPI** + Pydantic | Validación y tipado de datos, documentación OpenAPI automática (de ahí se generan los tipos del frontend) y llamadas asíncronas a APIs externas. |
| Cálculo | **pandas + NumPy**; indicadores técnicos implementados en el proyecto | Son ~15 fórmulas simples. Así no se depende de pandas-ta (anunció que podía archivarse) ni de TA-Lib (requiere una librería en C). TA-Lib se usa solo en pruebas, como referencia. |
| Calendario bursátil | **pandas_market_calendars** | Días hábiles y feriados de NYSE: saber si hubo mercado y cuál es el último cierre válido. |
| HTTP y resiliencia | **httpx2** + **tenacity** + limitador de peticiones propio por proveedor | Respetar el límite de cada API y reintentar con espera creciente ante errores 429. `httpx2` es el fork de httpx que mantiene Pydantic; Starlette (base de FastAPI) ya lo usa en su cliente de pruebas. |
| Base de datos | **PostgreSQL** | Soporta sin bloqueos que el job escriba mientras la API lee. JSONB para guardar las respuestas crudas de las APIs. Se mueve igual a la nube. |
| ORM y migraciones | **SQLAlchemy 2** + **Alembic** | Estándar en Python; cambios de esquema versionados. |
| Jobs programados | Proceso *worker* propio: revisa cada minuto qué horarios quedaron pendientes según `job_runs` | Cubre unos cuantos jobs diarios sin Redis ni Celery. Se descartó APScheduler (2026-11-25): su calendario vive en memoria y no sabe qué se perdió mientras WSL estuvo cerrado; al calcularlo contra la base, la recuperación y la deduplicación salen solas (2.3). |
| Frontend | **React + TypeScript + Vite** (SPA) | Interfaz muy interactiva: pestañas, gráficas sincronizadas, formularios con recálculo en vivo. No hace falta render en servidor ni SEO. |
| Datos en el frontend | **TanStack Query** | Caché, estados de carga y reintentos por sección de la pantalla. |
| Contrato API ↔ frontend | **openapi-typescript** | Tipos de TypeScript generados desde el OpenAPI de FastAPI, sin duplicar modelos a mano. |
| Gráficas de precio | **TradingView Lightweight Charts v5** | Especializada en velas financieras, con zoom fluido. Desde la v5 trae paneles múltiples (volumen, RSI, MACD). Licencia Apache 2.0, que exige mostrar la atribución a TradingView. |
| Resto de gráficas | **Apache ECharts** | Una sola librería cubre línea, barras, heatmap, treemap, dispersión, histograma y football field; tema claro y oscuro. |
| Tablas | **TanStack Table** (v9) | Orden, filtros y columnas configurables (screener, estados financieros). La v9 registra cada función por separado (`tableFeatures`); la tabla de estados financieros es HTML propio porque sus columnas son periodos. |
| Componentes de UI | **Tailwind CSS** v4 + componentes propios | Componentes accesibles, modo oscuro, ligeros. En la fase 1 bastaron unos pocos componentes propios (pestañas como rutas, grupos de opciones, combobox de búsqueda); shadcn/ui queda como opción si la fase 2 necesita diálogos, popovers o formularios complejos. |
| Formularios | **React Hook Form** + **Zod** | Supuestos del DCF, filtros del screener. |
| Ejecución | **Docker Compose** | Todo se levanta con un comando, igual en local que en un servidor. |

Las versiones exactas quedan fijadas en `backend/uv.lock` y `frontend/pnpm-lock.yaml` (2026-11-23): Python 3.13, FastAPI 0.165, SQLAlchemy 2, pandas 3.1, PostgreSQL 18, React 19, Vite 8 y **TypeScript 6.0**. No se usa TypeScript 7 porque ya no expone la API de JavaScript del compilador que necesitan `typescript-eslint` y `openapi-typescript`.

### 2.3 Componentes y flujo de datos

```
   SEC EDGAR · yfinance · Finnhub · FRED · Alpaca/Tiingo · (FMP de pago)
           ▲                                        ▲
           │ bajo demanda                           │ job diario
           │ (fuera de la lista)                    │ (lista de interés)
   ┌───────┴────────┐                       ┌───────┴────────┐
   │ api            │                       │ worker         │
   │ FastAPI        ├──────┐         ┌──────┤ jobs + job_runs│
   └───────┬────────┘      │         │      └────────────────┘
           │            ┌──┴─────────┴──┐
           │            │  PostgreSQL   │
           │            └───────────────┘
           │ REST / JSON
   ┌───────┴────────┐
   │ Frontend React │
   │ (SPA)          │
   └────────────────┘
```

`api` y `worker` son dos procesos que usan el mismo paquete de Python: `providers/` → `normalization/` → `analytics/` → `db/`.

| Proceso | Responsabilidad |
|---------|-----------------|
| **api** | Expone los endpoints REST y sirve el frontend ya compilado, todo en un solo puerto. Si piden un ticker sin datos o con datos vencidos, lo descarga en ese momento, lo guarda y responde. |
| **worker** | Corre los jobs programados (tabla abajo). |
| **db** | PostgreSQL. Guarda datos de mercado, fundamentales normalizados, métricas, respuestas crudas y datos del usuario. |
| **frontend** | SPA en React. En producción la sirve `api`; en desarrollo corre el servidor de Vite con un proxy hacia `api`. |

**Jobs del worker** (los horarios van en zona horaria de Nueva York, para que sigan el horario de verano de EUA):

| Job | Cuándo | Qué hace |
|-----|--------|----------|
| Precios y macro | Días hábiles de NYSE, 18:30 | Precios de la lista de interés, de las posiciones abiertas del portafolio y benchmarks, series de FRED. Recalcula indicadores, métricas y señales. |
| Filings | Diario | Revisa en SEC `submissions` si hay 10-Q/10-K nuevos de la lista. Si los hay, descarga `companyfacts` y recalcula fundamentales, ratios y scores. Calcula los estados point-in-time que falten (3.3). |
| Analistas y eventos | Diario | Recomendaciones, sorpresas, calendario, insiders y noticias (Finnhub); califica el tono de los titulares nuevos (3.4). |
| Perfiles y pares | Semanal | Perfil, industria y pares. |
| Cotizaciones de la lista | Cada hora con el mercado abierto (15 min, 30 min, 2 h o apagado, a elegir en la lista) | Precio del momento de la lista de interés y su snapshot a ese precio, aparte del de cierre (M1, 4.5.2), más sus barras de 15 min de las últimas 5 sesiones (M2). |
| Mantenimiento | Semanal | Limpieza de caché vencida y respaldo de la base (`pg_dump`). |

- **Recuperación sin repeticiones:** como WSL se abre a mano (6.3), lo normal es que al arrancar haya horarios que pasaron con todo apagado. Cada minuto, el worker calcula el último horario de cada job y lo compara con `job_runs`:
  - Varios horarios perdidos del mismo job (por ejemplo, tres días con WSL cerrado) se cubren con **una sola** ejecución, la del horario más reciente. No se corre una por día: cada job descarga desde lo último guardado.
  - Si la ejecución falla por completo o se corta (WSL cerrado a la mitad), se reintenta cada 30 min, hasta 3 veces por horario. Si solo falló una parte (`partial`), no se reintenta: eso se vuelve a pedir en el siguiente horario o al abrir la ficha.
  - Dentro de cada job, lo que ya está al día no se vuelve a pedir (3.7). Por ejemplo, si se abre WSL a las 18:20 y la recuperación ya trajo el cierre del día, el job de las 18:30 corre sin llamar a ningún proveedor.
  - Un candado de Postgres (`pg_try_advisory_lock`) impide que dos workers sobre la misma base corran a la vez, y los jobs van en serie.
- **Alertas (3.2):** al final de los jobs de precios, filings y analistas se revisan las alertas con lo recién guardado y los avisos nuevos se mandan por Telegram en un solo mensaje. Los tickers con alguna alerta activa entran a los jobs igual que los de la lista.
- **Actualización manual:** un botón "Actualizar ahora" en la lista de interés deja una solicitud en la base y el worker la toma en menos de un minuto. Así nunca corren dos actualizaciones a la vez.

### 2.4 Capa de proveedores

- Una interfaz por tipo de dato: precios, fundamentales, perfil, analistas, insiders, noticias, macro.
- Cada adaptador (yfinance, SEC, Finnhub, FRED, Alpaca, Tiingo; FMP en el futuro):
  - convierte la respuesta a un esquema interno (Pydantic);
  - declara sus límites y tiene su propio limitador de peticiones;
  - guarda la respuesta cruda con fecha, para reprocesar sin volver a llamar a la API y para depurar.
- La prioridad de proveedores por tipo de dato se configura así:

```yaml
precios:        [yfinance, alpaca, tiingo]
fundamentales:  [sec_edgar]          # + fmp si se contrata
estimados:      [yfinance]           # + fmp si se contrata
analistas:      [finnhub, yfinance]
noticias:       [finnhub]
macro:          [fred]
```

- **Respaldo automático:** si un proveedor falla (error, 429 o dato vacío), se intenta el siguiente. Cada registro guarda qué fuente lo produjo, para mostrarlo en la interfaz.
- **Agregar un proveedor de pago** = escribir su adaptador + agregarlo a esta configuración + poner su API key en `.env`.

### 2.5 Dónde y cuándo se calcula

| Cálculo | Estrategia |
|---------|-----------|
| Fundamentales normalizados, ratios y scores | Se calculan cuando llegan datos nuevos y se guardan como series por periodo. |
| Indicadores técnicos y métricas de riesgo | Se calculan en cada petición: ~5,000 filas por ticker, tarda milisegundos. Así no hay que guardar cada indicador con cada parámetro. |
| Snapshot de la lista de interés | Cada día se guarda una "foto" con el último valor de cada métrica y señal de cada ticker de la lista. Esto alimenta el screener y el dashboard. |
| Screener | Con ≤ 100 tickers, el backend manda el snapshot completo y el navegador filtra y ordena al instante. Los filtros guardados viven en la base. |
| DCF | Un endpoint recibe los supuestos y devuelve el valor y la tabla de sensibilidad. El formulario lo llama con un pequeño retraso (*debounce*) para que el recálculo se sienta en vivo. Los valores precargados (FCF, beta, tasa libre de riesgo, deuda neta) salen de la base. |

Todas las fórmulas viven en Python (`analytics/`), en un solo lugar y con pruebas (sección 5). El frontend solo presenta.

### 2.6 Frontend

- **Rutas:** `/` dashboard de mercado · `/lista` lista de interés y screener · `/empresa/:ticker/:pestaña` ficha · `/comparar?t=A,B,C` · `/datos` estado de datos · `/glosario` · `/portafolio`, `/portafolio/analisis`, `/portafolio/dividendos` y `/portafolio/transacciones`.
- **Carga por pestaña:** cada pestaña de la ficha pide sus datos por separado. El resumen aparece rápido y lo pesado (los financieros de la SEC en la primera consulta de un ticker) muestra su propio indicador de carga.
- **Formato centralizado** (`lib/format.ts`): `Intl.NumberFormat` con locale `es-MX` (punto decimal, como en los datos de EUA) y las abreviaturas de 1.17.
- **Tema:** colores semánticos y modo claro/oscuro con variables CSS, compartidas por ECharts y Lightweight Charts.
- **Atribución:** aviso visible de TradingView, como exige su licencia.

### 2.7 Configuración y seguridad

- API keys (FRED, Finnhub, Alpaca, Tiingo, FMP a futuro), el token del bot de Telegram (3.2) y el `User-Agent` que exige la SEC (nombre + correo) van en `.env`, fuera de git. En el repo va un `.env.example` con las variables vacías.
- **En local:** la app escucha solo en `localhost`; sin login.
- **En la nube (si se decide):** no se expone abierta a internet. El acceso sería por VPN privada (ej. Tailscale) o detrás de un proxy con autenticación.
- **Respaldo semanal:** los datos de mercado se pueden volver a descargar, pero la lista de interés, los filtros y los escenarios DCF son del usuario.

### 2.8 Despliegue

| Etapa | Dónde | Notas |
|-------|-------|-------|
| **1 (elegida)** | Local, con Docker Compose: `db`, `api`, `worker` | Docker arranca junto con WSL, que se abre a mano (6.3). Si WSL está cerrado a la hora del job, se recupera al abrirlo (2.3). |
| **2 (opcional)** | El mismo `docker-compose.yml` en un servidor pequeño en la nube (VPS de 1–2 GB de RAM, del orden de US$5–10/mes) | El job corre aunque la computadora esté apagada y la app se puede consultar desde el celular. |

**Entorno WSL2:** el proyecto está hoy en `/mnt/c/...`, el disco de Windows. Desde WSL2 ese disco es lento para instalar dependencias (`node_modules`, entornos virtuales) y la recarga automática puede no detectar cambios. **Decisión:** mover el repositorio al sistema de archivos de Linux, en `~/projects/S15`, y abrirlo con VS Code mediante la extensión WSL.

### 2.9 Herramientas de desarrollo

| Área | Backend | Frontend |
|------|---------|----------|
| Dependencias | uv | pnpm |
| Lint y formato | Ruff | ESLint + Prettier |
| Tipos | mypy | TypeScript en modo estricto |
| Pruebas | pytest. Respuestas de APIs grabadas (pytest-recording) para no llamar APIs reales; TA-Lib como referencia de indicadores | Vitest; Playwright para flujos clave (opcional) |
| Versiones | git + repositorio privado en GitHub | — |
| CI (opcional) | GitHub Actions: lint + pruebas en cada push | — |

### 2.10 Estructura del repositorio

```
S15/
├── PLAN.md
├── docker-compose.yml
├── .env.example
├── backend/
│   ├── pyproject.toml
│   ├── alembic/                  # migraciones
│   ├── src/app/
│   │   ├── api/                  # routers de FastAPI por módulo
│   │   ├── worker/               # scheduler y definición de jobs
│   │   ├── providers/            # un adaptador por fuente + prioridades
│   │   ├── normalization/        # mapeo XBRL → conceptos, TTM, Q4
│   │   ├── analytics/            # técnico, fundamentales, scores, riesgo, valoración
│   │   ├── db/                   # modelos SQLAlchemy y consultas
│   │   └── core/                 # configuración, logs, límites, calendario
│   └── tests/
│       └── fixtures/             # respuestas de APIs grabadas
└── frontend/
    ├── package.json
    └── src/
        ├── routes/               # dashboard, lista, empresa, comparar, datos
        ├── components/
        │   ├── charts/           # velas, línea, heatmap, football field…
        │   ├── tables/
        │   └── kpi/
        ├── api/                  # tipos y cliente generados desde OpenAPI
        └── lib/                  # formato de números, tema, utilidades
```

### 2.11 Observabilidad

Las APIs gratuitas fallan con frecuencia, así que el estado de los datos debe estar a la vista:
- Logs estructurados (JSON) de `api` y `worker`.
- Tabla de ejecuciones de jobs: inicio, fin, estado y errores por ticker y fuente.
- Vista **Estado de datos** (`/datos`): última actualización por fuente y ticker, errores recientes y cuota usada de cada API.

### 2.12 Alternativas consideradas

| Elegido | Alternativa | Por qué no, por ahora |
|---------|-------------|-----------------------|
| React | Streamlit / Dash (todo en Python) | Más rápidos para prototipar, pero limitados para la ficha con pestañas, gráficas sincronizadas y formularios en vivo. |
| PostgreSQL | SQLite / DuckDB | SQLite es viable y más simple, pero maneja peor las escrituras concurrentes del job y la API. DuckDB es excelente para análisis, pero solo un proceso puede escribir a la vez. |
| Worker propio con horario en la base | APScheduler / Celery + Redis | APScheduler guarda su calendario en memoria y no detecta lo que se perdió con WSL cerrado. Celery + Redis es demasiada infraestructura para unos cuantos jobs diarios. |
| Indicadores propios | pandas-ta / TA-Lib | pandas-ta tiene su continuidad en duda y TA-Lib depende de una librería en C. TA-Lib queda solo para validar. |
| SPA con Vite | Next.js | No se necesita render en servidor ni SEO para un solo usuario. |
| Lightweight Charts + ECharts | Plotly o Recharts para todo | Plotly es pesada; Recharts no trae velas ni heatmap. |

### 2.13 Decisiones técnicas (2026-11-22)

| Pregunta | Decisión |
|----------|----------|
| Stack | Python (FastAPI + PostgreSQL) en el backend; React + TypeScript + Vite en el frontend |
| Despliegue inicial | Local con Docker Compose; la nube (VPS) queda como opción posterior |
| Ubicación del proyecto | Sistema de archivos de Linux en WSL: `~/projects/S15` |
| Repositorio | Público en GitHub (privado hasta la revisión de seguridad del 2026-12-01) |

Sin preguntas abiertas en esta sección.

**Acciones derivadas** (antes de empezar a programar):
1. Mover la carpeta del proyecto desde el disco de Windows (`/mnt/c/...`) a `~/projects/S15`.
2. Inicializar git y crear el repositorio privado en GitHub.

---

## 3. Modelo de datos y pipeline de ingesta

### 3.1 Principios

- **Idempotencia:** cada carga hace *upsert* por llave natural (ej. instrumento + fecha). Repetir un job nunca duplica datos.
- **Crudo primero:** la respuesta de la API se guarda comprimida antes de procesarla. Si cambia una regla de normalización, se reprocesa sin volver a llamar a la API.
- **Trazabilidad:** cada registro guarda su proveedor (`source`) y su fecha de carga.
- **Formato largo para fundamentales y métricas:** una fila por empresa + periodo + concepto. Agregar un concepto o un ratio no requiere migración.
- **Tipos numéricos:** `double precision` (float64, igual que pandas) para datos de mercado y métricas; `numeric` solo para el portafolio de la fase 3.

### 3.2 Modelo de datos

#### Catálogo e instrumentos

| Tabla | Llave | Columnas principales | Fase |
|-------|-------|----------------------|------|
| `ticker_catalog` | `ticker` | `cik`, `name`, `exchange`, `updated_at`. Catálogo completo de la SEC para la búsqueda (~10 mil filas) | MVP |
| `instruments` | `id` (único por `symbol`) | `symbol`, `type` (acción / ETF), `name`, `cik`, `exchange`, `currency`, `is_active` | MVP |
| `company_profiles` | `instrument_id` | `sic`, `sic_description`, `sector`, `industry`, `description`, `employees`, `website`, `fiscal_year_end`, `filer_type` (10-K / 20-F), `source`, `updated_at` | MVP |
| `peers` | `instrument_id` + `peer_symbol` | `position`, `source` (proveedor o `manual`), `loaded_at` | Fase 2 (hecho, 2.5) |

#### Mercado

| Tabla | Llave | Columnas principales | Fase |
|-------|-------|----------------------|------|
| `prices_daily` | `instrument_id` + `date` | `open`, `high`, `low`, `close` (ajustado por splits), `adj_close` (splits + dividendos), `volume`, `source` | MVP |
| `corporate_actions` | `instrument_id` + `date` + `type` | `type` (dividendo / split), `value`, `source` | MVP |
| `intraday_quotes` | `instrument_id` | `session_date`, `quote_at`, `price`, `open`, `high`, `low`, `volume` (del día), `source`, `snapshot` (JSON: el de la lista con la cotización como barra provisional) | 2026-12-07 (M1, 4.5.2) |

#### Fundamentales

| Tabla | Llave | Columnas principales | Fase |
|-------|-------|----------------------|------|
| `xbrl_facts` | `instrument_id` + `taxonomy` + `tag` + `unit` + `period_start` + `period_end` + `accession` | `value`, `form`, `filed`, `fy`, `fp`, `frame`. Solo los tags del mapa de conceptos; el JSON completo queda en `raw_responses` | MVP |
| `financials` | `instrument_id` + `period_type` + `period_end` + `concept` | `period_type` (Q / FY / TTM), `period_start`, `fiscal_year`, `fiscal_quarter`, `value`, `source_tag`, `derived` (sí/no), `filed` | MVP |
| `fundamental_metrics` | `instrument_id` + `period_type` + `period_end` + `metric` | `value`. Ratios que no dependen del precio: márgenes, ROE, rotaciones, crecimiento | MVP |
| `scores` | `instrument_id` + `period_end` + `score` | `fiscal_year`, `value`, `details` (JSON con el resultado de cada criterio o componente, el modelo, la zona y el motivo si es N/A) | Fase 2 (hecho, 2.3) |
| `fundamentals_pit` | `instrument_id` + `filed` | `version`, `period_end`, `state` (JSON con lo que se conocía ese día: TTM, métricas TTM y del último año fiscal, F-Score). Uno por fecha de 10-K/10-Q | Fase 3 (hecho, 3.3) |

Los múltiplos de valoración (P/E, EV/EBITDA…) no se guardan por periodo porque dependen del precio de cada día. Se calculan al vuelo: precio del día ÷ métrica TTM vigente en esa fecha. Su último valor queda en el snapshot.

#### Analistas, eventos y flujos *(fase 2, hecho en 2.6)*

| Tabla | Llave | Columnas principales |
|-------|-------|----------------------|
| `analyst_recommendations` | `instrument_id` + `period` | `strong_buy`, `buy`, `hold`, `sell`, `strong_sell` |
| `price_targets` | `instrument_id` + `as_of` | `low`, `mean`, `median`, `high`, `analysts` |
| `estimates` | `instrument_id` + `as_of` + `period` | `eps_avg`, `eps_low`, `eps_high`, `revenue_avg`, `analysts` |
| `earnings` | `instrument_id` + `period_end` | `report_date`, `eps_actual`, `eps_estimate`, `surprise_pct` |
| `calendar_events` | `instrument_id` + `date` + `type` | `type` (earnings / ex-dividendo / pago / split), `details` |
| `insider_transactions` | `instrument_id` + id del proveedor | `filing_date`, `transaction_date`, `name`, `title`, `code`, `shares`, `price`, `value`, `shares_after` |
| `institutional_holdings` | `instrument_id` + `report_date` + `holder` | `shares`, `value`, `pct_outstanding`, `change` |
| `short_interest` | `instrument_id` + `settlement_date` | `short_shares`, `pct_float`, `days_to_cover` |
| `news` | `instrument_id` + `url` | `published_at`, `headline`, `summary`, `publisher`, `sentiment` (positiva / neutral / negativa), `sentiment_score` (−1 a 1), `sentiment_model` (modelo y versión con que se calificó; 3.4) |
| `insider_roster` | `instrument_id` + `name` | `position`, `shares` (cargo de cada insider, de yfinance) |
| `ownership_summary` | `instrument_id` + `as_of` | `insiders_pct`, `institutions_pct`, `institutions_float_pct`, `institutions_count` |

Todas llevan además `source` y `loaded_at`. Cambios al construirlo (2.6): `news` lleva el instrumento en la llave porque una nota puede ser de varias empresas de la lista; `estimates` guarda también el rango de ingresos, el crecimiento, `trend` (EPS de hace 7/30/60/90 días) y `revisions`; `earnings` guarda año y trimestre fiscal; el cargo del insider vive en `insider_roster` y se empata al leer.

#### Macro

| Tabla | Llave | Columnas principales | Fase |
|-------|-------|----------------------|------|
| `macro_series` | `series_id` | `name`, `units`, `frequency`, `source` | MVP (solo tasa libre de riesgo); completo en fase 2 |
| `macro_observations` | `series_id` + `date` | `value` | Igual |

#### Datos del usuario

| Tabla | Llave | Columnas principales | Fase |
|-------|-------|----------------------|------|
| `watchlist_items` | `instrument_id` | `added_at`, `notes` | Fase 2 (hecho, 2.1) |
| `tags`, `watchlist_item_tags` | `id` / `item` + `tag` | `name` (único), `color` (posición 1–6 de la paleta categórica) | Fase 2 (hecho, 2.1) |
| `saved_screens` | `id` | `name` (único), `filters`, `columns`, `sort` (JSON), `created_at`, `updated_at` | Fase 2 (hecho, 2.2) |
| `dcf_scenarios` | `id` (`instrument_id` + `name` único) | `instrument_id`, `name`, `assumptions` y `result` (JSON: precio, valor por acción y upside al guardarlo), `created_at` | Fase 2 (hecho, 2.4) |
| `metrics_snapshot` | `instrument_id` + `as_of` | `metrics` (JSON con el último valor de cada métrica y señal) | Fase 2 (hecho, 2.1) |
| `portfolio_transactions` | `id` | `type` (buy / sell / dividend / deposit / withdrawal), `date`, `instrument_id` (RESTRICT; nulo en depósitos y retiros), `quantity`, `price`, `fees`, `amount` (numeric), `notes`. Un CHECK exige los campos de cada tipo | Fase 3 (hecho, 3.1) |
| `alert_rules` | `id` | `kind` (price / sma_cross / rsi / score / earnings), `scope` (ticker / watchlist / portfolio / tracked), `instrument_id` (solo con scope ticker; CASCADE), `params` (JSON: dirección, nivel, umbral, score o días), `base_date` (último cierre al capturar un nivel de precio, para ajustarlo por splits), `active`, `note`. CHECKs: ticker ⇔ instrumento; precio solo de un ticker | Fase 3 (hecho, 3.2) |
| `alert_states` | `rule_id` + `instrument_id` | `as_of`, `state` (JSON: si se cumple, el score o la fecha de reporte; nulo si no hay dato), `summary` (lo que vio la última revisión) | Fase 3 (hecho, 3.2) |
| `alert_events` | `id` (`rule_id` + `instrument_id` + `date` único) | `rule_id` (SET NULL al borrar la regla), `instrument_id`, `date` (sesión del cruce), `kind`, `message`, `details` (JSON), `created_at`, `read_at`, `notified_at` | Fase 3 (hecho, 3.2) |

#### Operación

| Tabla | Llave | Columnas principales | Fase |
|-------|-------|----------------------|------|
| `raw_responses` | `id` | `provider`, `endpoint`, `params`, `instrument_id`, `fetched_at`, `status`, `payload` (comprimido) | MVP |
| `api_calls` | `id` | `provider`, `endpoint`, `ts`, `status`, `latency_ms`. Alimenta el uso de cuota | MVP |
| `data_freshness` | `instrument_id` + `dataset` | `last_success_at`, `last_attempt_at`, `last_error`, `source` | MVP |
| `data_issues` | `id` | `instrument_id`, `dataset`, `check`, `details`, `detected_at`, `resolved` | MVP |
| `job_runs` | `id` | `job`, `scheduled_for` (horario que cubre), `started_at`, `finished_at`, `status` (`running`, `success`, `partial`, `error`, `interrupted`), `stats` (JSON), `error`, `request_id` (solicitud manual que la originó) | MVP (2026-11-25) |
| `job_requests` | `id` | `job`, `params`, `requested_at`, `picked_at`, `done_at` | Fase 2 (hecho, 2.1) |
| `intraday_bars` | `instrument_id`, `ts` (inicio de la barra) | `open`, `high`, `low`, `close` (sin ajustar), `volume`, `source`, `loaded_at` | 2026-12-07 (M2, 4.5.2) |
| `app_settings` | `key` | `value` (JSON), `updated_at`. Hoy solo `quote_interval_minutes` | 2026-12-07 (M1, 4.5.2) |

#### Retención y tamaño

| Datos | Retención |
|-------|-----------|
| `raw_responses` | Última respuesta por proveedor + endpoint + parámetros, más 30 días |
| `api_calls` | 90 días |
| `news` | 90 días |
| `metrics_snapshot` | 1 año (permite alertas por cambio de señal) |
| `intraday_quotes` | 7 días (la del día deja de usarse al llegar el cierre) |
| `intraday_bars` | 14 días (la vista Semana usa las últimas 5 sesiones) |
| Todo lo demás | Sin borrar |

Tamaño esperado: del orden de 1 GB o menos con ~100 tickers en la lista y algunos cientos consultados. El mayor volumen son `xbrl_facts` y `raw_responses`.

### 3.3 Etapas del pipeline

```
1. Extraer      proveedor → respuesta cruda → raw_responses
2. Validar      esquema (Pydantic) + controles de calidad (5.6) → data_issues
3. Normalizar   al formato interno (precios; hechos XBRL → financials)
4. Guardar      upsert idempotente
5. Derivar      financials → fundamental_metrics → scores → metrics_snapshot
6. Registrar    data_freshness, api_calls, job_runs
```

La misma secuencia corre en el job diario (lista de interés) y en la consulta bajo demanda (cualquier otro ticker).

### 3.4 Precios y acciones corporativas

- **Carga inicial:** historial completo disponible (ideal 20 años), en una llamada por ticker.
- **Actualización diaria:** últimos 10 días hábiles, para cubrir feriados y correcciones del proveedor.
- **Solo sesiones cerradas:** con el mercado abierto, Yahoo incluye la barra del día con el precio del momento. Se descarta (no se guardan barras posteriores a la última sesión cerrada y publicada): si se guardara, el job de la tarde la daría por el cierre (corregido el 2026-12-07, 4.5.2).
- **Split o dividendo nuevo:** si aparece uno en esa ventana, se vuelve a descargar el historial completo del ticker, porque el proveedor reajusta toda la serie hacia atrás.
- **Benchmarks** (SPY, QQQ, DIA, IWM y los 11 ETFs sectoriales): se actualizan siempre, estén o no en la lista.
- **Días esperados:** el calendario de NYSE (`pandas_market_calendars`) define qué días deben existir.

### 3.5 Fundamentales (SEC XBRL)

**Flujo:**
1. `company_tickers.json`: mapeo ticker ↔ CIK (semanal).
2. `submissions/CIK##########.json`: lista de filings. Se sigue solo si hay un 10-K o 10-Q (o enmienda /A) más reciente que el último procesado.
3. `api/xbrl/companyfacts/CIK##########.json`: todos los hechos XBRL de la empresa.
4. **Filtrar:** formas 10-K, 10-Q y sus enmiendas; unidades USD, USD/acción y acciones; solo los tags del mapa de conceptos más los de `dei`.
5. **Clasificar cada hecho por duración:** ~3 meses (trimestre), ~6 o ~9 meses (acumulado del año), ~12 meses (anual) o instantáneo (saldo de balance).
6. **Construir periodos:**
   - Trimestre: el hecho de 3 meses si existe. Si no, acumulado − acumulado anterior; el flujo de efectivo de los 10-Q casi siempre viene acumulado.
   - Q4 = anual − acumulado a 9 meses.
   - TTM = suma de 4 trimestres (flujos) o último trimestre (saldos). EPS TTM = suma de los 4 EPS diluidos trimestrales.
7. **Varios valores para un mismo periodo:** se muestra el del filing más reciente. Se guarda `filed` para reconstruir la versión point-in-time: el 3.3 normaliza, para cada fecha de filing, solo los hechos presentados hasta ese día y lo guarda en `fundamentals_pit`.
8. **Conceptos derivados** cuando la empresa no los reporta: `utilidad bruta = ingresos − costo de ventas`, `EBITDA = EBIT + D&A`, `deuda total = deuda LP + porción circulante + préstamos CP`, etc.

**Trampas conocidas:**
- En `companyfacts`, `fy` y `fp` corresponden al filing, no al periodo del hecho: un 10-K trae comparativos de años anteriores con el año del filing. Los periodos se identifican por `start` y `end`.
- Años fiscales no calendario (cierre en enero, junio, septiembre…): el trimestre fiscal se calcula con el `fiscal_year_end` del perfil.
- Cambios de tag con el tiempo (ej. la adopción de `RevenueFromContractWithCustomer…` con ASC 606 en 2018): las prioridades del mapa cubren la serie completa.
- Emisores extranjeros que presentan 20-F con IFRS no tienen 10-Q ni tags `us-gaap`; ver la decisión en 3.9.

**Trampas encontradas en el spike 0.6 (2026-11-26) y cómo se resuelven** (detalle y ejemplos en [`docs/validacion-muestra.md`](docs/validacion-muestra.md)):
- **Acciones con escala equivocada:** algunos emisores reportan las acciones promedio en miles o millones con unidad `shares` (MCD desde 2023; KO y NVDA en filings viejos). Si utilidad neta ÷ EPS del mismo periodo da 10³ o 10⁶ veces la cifra reportada (±25 %), se multiplica y se registra `escala_acciones_corregida`.
- **Cambio de CIK** por una reorganización como holding (XOM en 2026, con un 8-K12B): el historial queda en el CIK anterior. El mapa `normalization/predecessors.yaml` (CIK actual → anteriores) combina los hechos, y en los periodos repetidos gana el filing más reciente. Un 8-K12B de los últimos 3 años sin entrada en el mapa se registra como `emisora_sucesora`.
- **Balances con varias vintages:** un filing posterior puede reexpresar solo el capital (MSFT, ASC 606). Cada balance se arma con un solo filing: el más reciente que trae `Assets` y `LiabilitiesAndStockholdersEquity` en esa fecha. No basta el último que trae el activo, porque los datos trimestrales y el resumen de 5 años del 10-K solo traen el activo total (JPM, XOM). Los totales de la identidad del balance (activo, pasivo, capital, minoritario y capital temporal) solo se toman de ese filing.
- **El tag de ASC 606 puede ser solo una parte de los ingresos** (WMT: ventas netas sin membresías). `Revenues`, cuando existe, es el total del estado de resultados y va primero.
- **Respaldos de conceptos derivados:**
  - Deuda total = deuda total reportada (`LongTermDebt`, `DebtInstrumentCarryingAmount`) si no hay desglose corriente/no corriente (CRWV 2026).
  - EBITDA = utilidad antes de impuestos + intereses + D&A si no hay utilidad de operación (XOM).
  - Acciones diluidas = básicas si el EPS diluido es igual al básico (XOM desde 2014).
  - El capital temporal (NVDA 2016) cuenta en la identidad del balance y en el pasivo derivado.
- **Tags propios de la empresa** (extensiones como `nvda:`): no se mapean. El dato queda N/A, por ejemplo el capex de NVDA en FY2021.
- **Reproceso sin descargar:** `make renormalize [TICKERS=...]` vuelve a normalizar con las respuestas crudas guardadas en `raw_responses`. Solo descarga los `companyfacts` que falten, como el de un CIK anterior recién agregado al mapa. Cada normalización marca como resueltos los avisos de la anterior.

**Mapa de conceptos** (archivo versionado en el repo, `normalization/concepts.yaml`):

```yaml
revenue:
  type: flow            # se suma para TTM
  tags:
    - Revenues          # el total, cuando existe (spike 0.6)
    - RevenueFromContractWithCustomerExcludingAssessedTax
    - SalesRevenueNet
net_income:
  type: flow
  tags: [NetIncomeLoss, ProfitLoss]
operating_cash_flow:
  type: flow
  tags: [NetCashProvidedByUsedInOperatingActivities]
capex:
  type: flow
  tags: [PaymentsToAcquirePropertyPlantAndEquipment]
total_assets:
  type: instant         # saldo al cierre del periodo
  tags: [Assets]
diluted_shares:
  type: shares          # promedio del periodo; no se suma
  tags: [WeightedAverageNumberOfDilutedSharesOutstanding]
```

### 3.6 Otros datos

| Fuente | Endpoints / métodos | Notas |
|--------|---------------------|-------|
| Finnhub | `/stock/profile2`, `/stock/peers`, `/stock/recommendation`, `/stock/earnings`, `/calendar/earnings`, `/stock/insider-transactions`, `/company-news` | Todos en el plan gratuito (spike 0.5). El calendario se pide por ticker: la consulta de todo el mercado se corta en 1,500 eventos |
| yfinance | Historial de precios, acciones corporativas, tipo de instrumento, precio objetivo, estimados y revisiones, institucionales, short interest, fechas de dividendo | Ritmo conservador de peticiones. Precio objetivo, estimados, institucionales y short interest son de pago en Finnhub |
| FRED | `series/observations` | Carga inicial completa; después, incremental desde la última fecha guardada |

### 3.7 Política de frescura

| Dataset | Lista de interés | Fuera de la lista (bajo demanda) |
|---------|------------------|----------------------------------|
| Precios | Job diario; con el mercado abierto, cotización cada hora (o el intervalo elegido) | Se refresca si el último dato es anterior al último cierre hábil |
| Fundamentales | El job diario revisa `submissions` | Al consultar, si la última revisión tiene más de 24 h, se revisa `submissions`; `companyfacts` solo se descarga si hay filing nuevo |
| Perfil y pares | Semanal | 30 días |
| Analistas, precio objetivo, estimados | Diario | 24 h |
| Calendario e insiders | Diario | 24 h |
| Institucionales y short interest | Semanal | 7 días |
| Noticias | Diario, y al abrir la ficha si pasaron más de 6 h | 6 h |
| Macro | Diario | — |

### 3.8 Presupuesto de llamadas (job diario con 100 tickers)

| Proveedor | Llamadas aprox. | Límite | Ritmo usado | Tiempo |
|-----------|-----------------|--------|-------------|--------|
| yfinance | ~115 (100 + 15 benchmarks) | No publicado | 1 cada 1–2 s | 2–4 min |
| SEC | 100 `submissions` + `companyfacts` solo con filing nuevo (0–30 al día, más en temporada de reportes) | 10/s | 5/s | < 1 min |
| Finnhub | ~500 (recomendaciones, sorpresas, calendario, insiders y noticias × 100) + perfil y pares una vez por semana | 60/min | 50/min | ~10 min |
| FRED | ~20 series | 120/min | 60/min | Segundos |

Total: unos 10–15 minutos por día. La primera consulta de un ticker nuevo usa ~6–10 llamadas y tarda entre 5 y 15 segundos.

Cotizaciones de la lista (M1, 4.5.2): una llamada a yfinance por ticker y horario. Cada hora son 7 horarios por sesión: con 100 tickers, 700 llamadas al día y ~2.5 min por corrida al ritmo de 1 cada 1.5 s. Cada 15 min son 26 horarios (2,600 llamadas al día). Medido con la lista real: 12 tickers en 17 s.

### 3.9 Decisiones de la sección 3

| Pregunta | Decisión |
|----------|----------|
| Emisores extranjeros (20-F / IFRS, ej. ADRs) | Solo precio, técnico y riesgo: se muestran Resumen, Gráfica y Riesgo, y los fundamentales aparecen como "no disponibles (reporta 20-F)". Se puede ampliar más adelante |

---

## 4. Fases, entregables y roadmap

### 4.1 Vista general

```
Fase 0          Fase 1 (MVP)          Fase 2                     Fase 3
Preparación ──▶ Ficha de empresa ──▶ Lista de interés,      ──▶ Portafolio, alertas,
                bajo demanda          screener, valoración,      backtesting
                                      sentimiento, macro
```

Tamaño relativo de cada entregable, en días de trabajo enfocado: **S** ≈ 1–3 · **M** ≈ 4–8 · **L** ≈ 9–15. Es una estimación gruesa que se ajusta al cerrar la fase 0.

### 4.2 Fase 0 — Preparación

Entorno detectado el 2026-11-22: Python 3.12, Node 22, pnpm 10, uv, gh 2.62 y systemd activo en WSL (Ubuntu 24.04, WSL 2.4.11). Docker no estaba instalado; ese mismo día se instalaron Docker Engine 29.10 y Compose v5.8 (entregable 0.2).

| # | Entregable | Tamaño | Criterio de terminado |
|---|-----------|--------|-----------------------|
| 0.1 | Mover el proyecto a `~/projects/S15`, inicializar git y crear el repo privado en GitHub | S | Repo con `PLAN.md` y primer commit |
| 0.2 | Instalar Docker Engine en WSL y activarlo con systemd para que arranque junto con WSL (ver 6.3) | S | `docker compose version` funciona y, al abrir WSL, Docker y un contenedor de prueba con `restart: unless-stopped` arrancan solos |
| 0.3 | Esqueleto: `backend/` (uv, FastAPI con `/api/health`), `frontend/` (Vite + React + TS), `docker-compose.yml` con `db`, `api` y `worker` | S | `docker compose up` levanta los 3 servicios y el frontend muestra el estado de `/api/health`. Toda la API vive bajo `/api` para no chocar con las rutas del frontend |
| 0.4 | Calidad: Ruff, mypy, ESLint, Prettier, pytest, Vitest y GitHub Actions | S | El CI corre en cada push y pasa |
| 0.5 | Spike de APIs: obtener las keys (FRED, Finnhub, Alpaca o Tiingo) y probar cada endpoint del plan | S | Tabla de cobertura confirmada que reemplaza al Anexo A |
| 0.6 | Spike XBRL: descargar `companyfacts` de la muestra de validación (5.3) y probar el mapa de conceptos | M | `concepts.yaml` v0 reconstruye ingresos, utilidad neta, FCF y activos de toda la muestra |

### 4.3 Fase 1 — MVP: ficha de empresa

| # | Entregable | Tamaño |
|---|-----------|--------|
| 1.1 | Modelo de datos del MVP y migraciones (tablas marcadas MVP en 3.2) | M |
| 1.2 | Proveedores yfinance, SEC y FRED, con limitador, reintentos, respaldo y `raw_responses` | M |
| 1.3 | Normalización XBRL: trimestres, años, TTM, Q4 derivado y conceptos derivados | L |
| 1.4 | Analytics: indicadores técnicos (B), ratios (D) y riesgo (E), con pruebas de referencia | M |
| 1.5 | API: búsqueda, resumen, precios + indicadores, financieros, ratios, riesgo, estado de datos | M |
| 1.6 | Frontend base: layout, búsqueda, tema claro/oscuro, formato numérico, componentes (KPI, tabla, gráficas) | M |
| 1.7 | Frontend: ficha con las pestañas Resumen, Gráfica, Financieros, Ratios y Riesgo, más la vista Estado de datos | L |

**Criterio de terminado de la fase:**
- Cualquier acción de EUA que reporte 10-K/10-Q muestra sus 5 pestañas. Las que reportan 20-F muestran Resumen, Gráfica y Riesgo, con los fundamentales marcados como no disponibles.
- Las cifras de la muestra de validación (5.3) cuadran dentro de las tolerancias (5.4).
- La primera carga de un ticker nuevo tarda menos de 15 s y la carga con caché menos de 1 s.

### 4.3.1 Estado de las fases 0 y 1 (2026-12-01)

| # | Estado | Notas |
|---|--------|-------|
| 0.1–0.4 | Hecho | CI en verde en cada push (backend, frontend e imagen Docker). Dependabot mensual sin saltos de versión de Python, Node ni TypeScript. |
| 0.5 | Hecho (2026-12-01) | Probados con las keys reales FRED, Finnhub (plan gratuito) y yfinance; la cobertura confirmada reemplaza al Anexo A. Alpaca y Tiingo no se probaron (sin key) y no tienen adaptador: `providers.yaml` los lista como respaldo de precios, pero se ignoran con un aviso hasta escribirlo. El script `backend/scripts/provider_coverage.py` repite la prueba en la revisión trimestral (6.8). |
| 0.6 | Hecho (2026-11-26) | Corrió sobre la muestra real (5.3). Ingresos, utilidad neta, FCF y activos se reconstruyen en todas las empresas con 10-K; las excepciones están documentadas en 3.5. Las trampas nuevas que aparecieron están en 3.5. Las cifras quedaron como prueba de regresión con fixtures reales. Revisadas a mano contra los 10-K el 2026-11-27: cuadran exactas ([`docs/validacion-muestra.md`](docs/validacion-muestra.md)). |
| 1.1–1.5 | Hecho | 297 pruebas del backend al cerrar la fase 1 (410 con 2.1–2.4, 95 % de cobertura). Sin la SEC, la ficha muestra precio, técnico y riesgo y explica por qué faltan los fundamentales. |
| 1.6–1.7 | Hecho | Revisado con capturas en claro, oscuro y a 390 px de ancho. Las pestañas de fase 2 aparecen deshabilitadas. |
| Glosario | Hecho (2026-11-27) | Vista `/glosario` con 134 entradas (convenciones, ratios, riesgo, técnico y partidas con sus tags XBRL) y enlaces desde cada métrica de la ficha. Una prueba exige entrada para cada dato nuevo. |
| Worker (adelanto de 2.1) | Hecho (2026-11-25) | Recuperación sin repeticiones (2.3) con `job_runs`, y el job `precios_macro` (SPY y DTB3, días hábiles de NYSE a las 18:30). |

**Fase 1 cerrada (2026-11-27).** Se cumplen los tres criterios:
- Las acciones con 10-K/10-Q muestran sus 5 pestañas, y TSM (20-F) muestra Resumen, Gráfica y Riesgo.
- Las cifras de la muestra (5.3) cuadran exactas con los 10-K. Se revisaron a mano el último año de cada empresa y el EPS ajustado por splits de NVDA, WMT y AMZN ([`docs/validacion-muestra.md`](docs/validacion-muestra.md)).
- La primera carga con la SEC activa tarda entre 2.5 y 9 s por ticker, y con caché menos de 1 s.

La restauración de un respaldo (6.5) también se probó: el dump del 2026-11-27 se restauró en una base temporal y coincidió el conteo de filas de las 16 tablas.

La 0.5 se cerró el 2026-12-01 con las keys de FRED y Finnhub (ver Anexo A).

**Decisiones de implementación de la fase 1:**
- La API vive bajo `/api` y es síncrona (FastAPI corre los endpoints en un pool de hilos); para un solo usuario no hace falta código asíncrono.
- EPS, DPS y acciones se ajustan por los splits posteriores a la fecha de presentación del filing: la SEC reexpresa los periodos en los filings nuevos, pero los años viejos solo aparecen en filings previos al split. Un split nuevo dispara el recálculo de los fundamentales.
- `fundamental_metrics` guarda `na_reason` para mostrar cada N/A con su motivo.
- Las llaves naturales con columnas nulas (`xbrl_facts.period_start`, `data_freshness.instrument_id`) usan `UNIQUE NULLS NOT DISTINCT`.
- La paleta de las gráficas es la referencia validada para daltonismo y contraste, en claro y oscuro; el mapa de calor de rendimientos usa azul↔rojo con punto medio gris, y cada cambio lleva flecha y signo.

### 4.4 Fase 2 — Lista de interés y análisis completo

| # | Entregable | Tamaño |
|---|-----------|--------|
| 2.1 | Lista de interés (agregar, quitar, etiquetas) + jobs del worker, botón "Actualizar ahora" y snapshot. La recuperación ya está hecha (4.3.1) | M |
| 2.2 | Screener: filtros, presets, filtros guardados y treemap | M |
| 2.3 | Scores: Piotroski, Altman Z y Z″ | S |
| 2.4 | Valoración: DCF con sensibilidad, DCF inverso, múltiplos históricos, Graham, DDM, football field y escenarios guardados | L |
| 2.5 | Proveedor Finnhub + pares + comparador | M |
| 2.6 | Sentimiento y eventos: analistas, precio objetivo, sorpresas, estimados, insiders, institucionales, short interest, noticias y calendario | L |
| 2.7 | Macro y dashboard de mercado | M |
| 2.8 | Técnico avanzado: soportes y resistencias, Fibonacci, marcadores de eventos en la gráfica | S |

**Criterio de terminado de la fase:**
- Durante 2 semanas de uso, cada vez que se abre WSL la lista de interés queda al día sin intervención, con una sola ejecución por job aunque se hayan perdido varios horarios (WSL se abre a mano, 6.3).
- Los módulos F a L están visibles y probados.

### 4.4.1 Estado de la fase 2 (2026-12-01)

| # | Estado | Notas |
|---|--------|-------|
| 2.8 | Hecho (2026-12-01) | Pestaña Gráfica: soportes y resistencias (pivotes agrupados, con sus toques), retrocesos de Fibonacci del rango visible y marcadores de resultados, dividendos, splits y compras o ventas de insiders, cada uno activable y con su lista en texto bajo la gráfica. Revisado con NVDA y AAPL reales en claro, oscuro y a 390 px. |
| 2.7 | Hecho (2026-12-01) | Dashboard de mercado en la página de inicio: índices (SPY, QQQ, DIA, IWM) con su cambio y sparkline, mapa de calor de los 11 sectores por periodo (1D a 1A), ganadoras y perdedoras del día y próximos eventos de la lista, 10 series de FRED agrupadas (tasas, economía, riesgo) con su cambio, historia a 1, 5 o 20 años y la curva de rendimientos de hoy contra hace un año. El job de precios descarga índices, ETFs sectoriales y 17 series cada día hábil. Revisado con datos reales en claro, oscuro y a 390 px. |
| 2.6 | Hecho (2026-12-01) | Pestaña Analistas e insiders: precio objetivo (rango con el precio y el promedio), recomendaciones por mes, sorpresas de EPS, estimados con su tendencia y revisiones, próximos eventos y último año, insiders (barras de compras y ventas en mercado por mes y tabla con cargo), institucionales, short interest, dividendo por acción por año y noticias. Próximos eventos también en el Resumen. El job `analistas_eventos` refresca todo cada día (institucionales cada semana). Revisado con AAPL y NVDA reales en claro, oscuro y a 390 px. |
| 2.5 | Hecho (2026-12-01) | Adaptador de Finnhub (perfil, pares, analistas, calendario, insiders y noticias; la 2.5 usa los dos primeros). Pestaña Pares con tabla por categoría coloreada por percentil, mediana de los pares, puntaje por categoría, dispersión y rendimiento en base 100 con el ETF sectorial; lista de pares editable. Comparador `/comparar` (hasta 5 tickers). Valoración por comparables (mediana y cuartiles de P/E, EV/EBITDA y P/FCF de los pares) en Valoración y en el football field. Sector por la industria de Finnhub. Revisado con NVDA y sus 10 pares reales en claro, oscuro y a 390 px. |
| 2.4 | Hecho (2026-11-27) | Pestaña Valoración: DCF por etapas con formulario y recálculo en vivo, flujos proyectados, sensibilidad WACC × g, DCF inverso, múltiplos históricos, Graham, DDM, football field y escenarios guardados. El DCF coincide con el cálculo a mano (±1e-6). Revisado con 8 empresas reales en claro, oscuro y a 390 px. Comparables queda para 2.5 (requiere pares). |
| 2.2 | Hecho (2026-11-27) | Screener en `/lista`: presets, filtros por rango, señal, sector, zona Z y etiquetas, columnas configurables, CSV, filtros guardados y mapa por sector. Revisado con 12 tickers reales en claro, oscuro y a 390 px. |
| 2.3 | Hecho (2026-11-27) | Sección «Scores de calidad» arriba de los ratios: F-Score con checklist y barras por año, Z de Altman con barra de zonas, componentes y serie por año. Ambos entran al snapshot y al screener. Revisado con datos reales: AAPL F = 9 y Z = 13.2; JPM N/A por financiera; XOM y MCD con 8 criterios evaluables (no reportan costo de ventas). |
| 2.1 | Hecho (2026-11-27) | Vista `/lista` con notas y etiquetas, botón en la ficha, snapshot diario y jobs `filings` (diario, 07:00), `precios_macro` (días hábiles, 18:30) y `mantenimiento` (domingos, 03:00). «Actualizar ahora» probado con un worker real: 4 consultas a la SEC para 4 acciones y ninguna repetición de horarios. Respaldo automático en `mantenimiento` desde el 2026-12-01 (ver decisiones). |

**Decisiones de implementación de la fase 2:**
- **Sector a partir del SIC** (`normalization/sectors.py`): la SEC no publica sector, así que cada rango SIC se asigna a uno de los 11 sectores de los ETFs SPDR. Es aproximado (Alphabet queda en Tecnología, Visa en Industrial); con Finnhub (2.5) se puede usar la industria del proveedor.
- **Snapshot:** `metrics_snapshot.metrics` guarda `values` (números), `flags` (señales sí/no), `na` (motivo de cada N/A), `spark` (cierres semanales de un año), sector e industria. Se arma solo con datos guardados, con las mismas funciones de la ficha (`services/ratios.py` comparte el cálculo de los ratios actuales con la pestaña Ratios). Los rendimientos de la lista son totales (con dividendos).
- **Al agregar un ticker** se descargan sus datos en ese momento, como al abrir la ficha, y se guarda su snapshot; así aparece completo sin esperar al job.
- **«Actualizar ahora»** corre `filings` y `precios_macro` con `job_runs.request_id` apuntando a la solicitud. Esas ejecuciones empiezan después del horario pendiente, así que lo cubren y no se repite. La revisión de `submissions` sí se repite (una consulta ligera por ticker); los precios al día no se vuelven a pedir.
- **Un split detectado por el job de precios** recalcula los fundamentales en ese momento, sin esperar al job de filings.
- **Retención:** de `raw_responses` se conserva el último lote (lo descargado en la misma hora) por proveedor + endpoint + instrumento + parámetros sin `start`. La SEC no lleva el CIK en los parámetros, así que agrupar solo por parámetros dejaría una sola respuesta de `companyfacts` para todas las empresas.
- **Piotroski:** se calcula por año fiscal con tres años seguidos (el activo inicial de cada año es el cierre del anterior). Sin deuda de largo plazo reportada se toma 0, y sin deuda en ninguno de los dos años el criterio cuenta como cumplido. "No emitió acciones" se mide con las acciones diluidas promedio. Una diferencia menor a 1e-9 relativo es ruido de punto flotante y no cuenta como mejora. Si un criterio no se puede evaluar, el puntaje cuenta solo los evaluables ("6 de 8"); con menos de 7, N/A. Las financieras quedan N/A.
- **Altman:** Z original para manufactura (SIC 2000–3999) y Z″ para el resto; N/A para financieras. La historia por año fiscal usa el precio al cierre del año; el valor actual, el último TTM y el precio del día, como los múltiplos. Sin EBIT reportado se usa utilidad antes de impuestos + intereses.
- **Screener:** un filtro de rango incluye sus extremos y un valor N/A no lo cumple. Umbrales de los presets: Value (P/E ≤ 15, P/B ≤ 2, F-Score ≥ 7); Quality (ROIC > 15 %, desviación estándar del margen operativo de 5 años ≤ 3 puntos, deuda neta / EBITDA < 2); Growth (CAGR de ingresos a 3 años ≥ 15 %); Dividendos (yield ≥ 3 %, payout ≤ 70 %, CAGR del DPS a 5 años > 0); Momentum (precio > SMA 200 y rendimiento total positivo a 6 y 12 meses). El golden cross es reciente si ocurrió en las últimas 20 sesiones.
- **Magic Formula:** el ranking es relativo a la lista, así que no se guarda en el snapshot: la API lo calcula al servir la lista. Retorno sobre capital = EBIT TTM / (activo circulante − pasivo circulante + PP&E neto). Excluye financieras y servicios públicos.
- **Snapshots de una versión anterior** (les faltan campos nuevos) se recalculan al servir la lista, y los scores de una empresa normalizada antes de existir la tabla se calculan al pedirlos. Así una actualización de la app no requiere `make renormalize`.
- **Mapa:** sectores → tickers, tamaño = market cap, color = rendimiento total del periodo en escala divergente rojo–gris–azul con límite fijo por periodo (±3 % en 1D hasta ±40 % en 1A). Los tickers sin market cap (ETFs) no aparecen y se indica cuántos son.
- **Valoración, supuestos precargados:** crecimiento de la etapa 1 = promedio del CAGR de ingresos de 3 y 5 años, acotado a 0–15 % (con solo el de 5 años, XOM partía del mínimo de 2020 y daba +337 %). β ajustada de Blume (2/3 β + 1/3) para el CAPM. R_f = DGS10; sin FRED, 4 % de referencia con aviso. Kd = intereses TTM / deuda promedio del último año (sin intereses: R_f + 1 %). Tasa efectiva TTM acotada a 0–50 % (sin dato: 21 %). Prima de riesgo 5 %, g terminal 2.5 %, 5 + 5 años. Crecimiento del DDM = CAGR del DPS de 5 años acotado a 0–5 % y al menos un punto debajo de Ke. Cada supuesto muestra su origen y se puede editar.
- **Valoración, cálculos:** el DCF descuenta al cierre de cada año y converge en línea recta al g terminal. El recálculo (`POST /valuation/dcf`) solo lee datos guardados. El DCF no aplica a financieras (sí el DDM, los múltiplos y Graham). Football field: DCF con WACC ±1 punto y g ±0.5; DDM con g ±0.5; múltiplos del cuartil 25 al 75 de 10 años; Graham y rango de 52 semanas como referencia.
- **DGS10** se descarga en el job de precios (junto a DTB3) y al abrir Valoración.
- **Orden de los entregables:** la 2.3 se hizo antes que la 2.2 porque el screener filtra por F-Score y zona Z.
- **Respaldo automático (2026-12-01):** la imagen instala `postgresql-client-18` del repositorio de PGDG (Debian trae el 17, que no respalda un servidor 18). El job `mantenimiento` escribe en el volumen `backups` del worker y copia a `BACKUP_COPY_DIR` (carpeta de Windows montada en el worker). El volumen evita el choque de usuarios: el contenedor corre con uid 1000 y la carpeta `backups/` del repo es del usuario de WSL; `/mnt/c` acepta cualquiera. Un fallo del respaldo o de la copia deja el job como parcial.
- **ETF y fondos detectados por el proveedor de precios (2026-12-01):** el historial de yfinance trae `instrumentType`; ETF y MUTUALFUND → `etf`. Al crear un instrumento solo se sabe de los benchmarks, así que VOO o IAU entraban como acción (IAU, SLV y USO presentan 10-K con SIC 6221 y caían en Financiero). Si una acción resulta ser ETF se borran su perfil y sus fundamentales; si después vuelve a reportarse como acción, se descargan de nuevo.
- **EBIT de respaldo:** sin utilidad de operación reportada (XOM), EBIT = utilidad antes de impuestos + intereses en EV/EBIT, earnings yield, retorno sobre capital, ROIC, cobertura de intereses y EBITDA (como ya hacía Altman). El margen operativo solo usa la utilidad de operación reportada.
- **Activo fijo con arrendamientos:** `ppe_net` toma como respaldo `PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAsset…`, que AMZN usa en sus 10-Q desde 2020.
- **Pares (2.5):** la lista es la de Finnhub (`/stock/peers`, misma industria, hasta 12). No se filtra por tamaño: Finnhub ya acota a la industria y, para una empresa gigante, casi ningún par tiene "tamaño similar" (NVDA no tendría ninguno); el market cap queda a la vista en la tabla y la dispersión, y la lista se edita a mano. Una lista editada queda como `manual` y el job ya no la reemplaza.
- **Datos de los pares bajo demanda:** `GET /peers` no descarga nada de los pares (tomaría ~40 s la primera vez); devuelve los que tienen snapshot vigente y los pendientes. El frontend pide `POST /compare/load/{t}` de dos en dos y vuelve a pedir la tabla tras cada uno. El snapshot de un par sirve 7 días; después se recalcula con precios al día. Los pares no entran a los jobs.
- **Percentil en el grupo:** (pares peores + ½ empates) / (n − 1) × 100, ajustado a la dirección de cada métrica (en valoración y deuda gana el más bajo). Tamaño, beta y dividend yield no se califican. Puntaje por categoría = promedio de los percentiles (mínimo 2 métricas). Mediana de los pares sin la empresa.
- **Comparables:** múltiplos actuales positivos de los pares con snapshot vigente; hacen falta 3 por múltiplo. Precio = mediana (rango del cuartil 25 al 75) × la métrica TTM de la empresa, con la misma fórmula de los múltiplos históricos. Valoración no descarga pares: si faltan, lo dice y manda a la pestaña Pares.
- **Sector por industria (2.5):** la industria de Finnhub (`finnhubIndustry`) se traduce a uno de los 11 sectores; para las que mezclan sectores ("Retail", "Consumer products", "Building") decide el SIC. Muestra de 90 empresas en el spike (Anexo A). Sin Finnhub, todo sale del SIC.
- **Job `analistas_eventos` (diario, 06:00):** industria y pares de la lista cada 7 días; bajo demanda, cada 30. Un fallo del proveedor no se reintenta sino hasta 1 hora después. Sin key no hay aviso en cada ficha (la industria es opcional).
- **Logs sin keys:** `httpx2` registra en INFO la URL completa (con `api_key` o `token`); se sube a WARNING.
- **Deuda cero:** una empresa que nunca reportó ninguna etiqueta de deuda (ALAB, MPWR) tiene deuda total 0, no "sin dato"; así tiene EV, ROIC y deuda/capital.
- **Fuentes de la 2.6:** Finnhub (API oficial) para recomendaciones, sorpresas, calendario, insiders y noticias; yfinance para lo que en Finnhub es de pago. De yfinance salen 4 peticiones por ticker: `info` (precio objetivo, short interest y fechas de dividendo, 2), estimados (1) e institucionales con el roster de insiders (1, semanal).
- **Historia que se acumula:** Finnhub solo da 4 trimestres de sorpresas y yfinance solo el último short interest (y el del mes anterior), así que `earnings` y `short_interest` crecen con cada consulta; `price_targets` y `estimates` guardan una fila por día.
- **Fecha de reporte:** la sorpresa (Finnhub `/stock/earnings`) no trae fecha; se toma del calendario del mismo trimestre fiscal, se carguen en el orden que sea.
- **Calendario:** se pide por ticker (35 días atrás y 120 adelante) y reemplaza esa ventana, para que una fecha movida no quede duplicada. Ex-dividendo y pago salen de `info` de yfinance; coinciden con el historial de precios (AAPL 12-nov-2026).
- **Insiders:** la primera vez se piden 2 años; después, desde el último filing menos 30 días. Un Formulario 4 repite líneas idénticas: se guarda una. El cargo se empata por apellido y algún nombre de pila, sin iniciales ni sufijos (Finnhub escribe "Kress Colette" y Yahoo "KRESS COLETTE M."). Las barras por mes solo cuentan compras (P) y ventas (S) en mercado, sin derivados.
- **Frescura de la 2.6:** 24 h bajo demanda (noticias 6 h, institucionales 7 días); el job usa 20 h para que un horario un poco más temprano que el de ayer no se salte la carga. Cada pestaña revisa solo los datasets que muestra. Los ETF no tienen analistas ni insiders.
- **Noticias:** se muestran 12 y un botón para ver todas (hasta 60 de 30 días); se borran a los 90 días. Los titulares se pintan como texto, nunca como HTML.
- **Refresco común:** `services/refresh.py` concentra la regla de frescura, el reintento tras 1 hora y el trato de "sin datos" y "sin key", para perfil, pares y los seis datasets de la 2.6.
- **Dashboard (2.7):** es la página de inicio (`/`); la búsqueda sigue en la barra superior. `GET /market` solo lee lo guardado; lo que falta la primera vez (antes del primer job) sale como pendiente y el frontend lo pide de dos en dos (`POST /compare/load/{t}` para los ETFs y `POST /market/series/{id}` para FRED, que solo acepta las series del dashboard).
- **Series y transformaciones:** DFF (y no FEDFUNDS, que es la misma tasa en mensual), DGS2, DGS10, T10Y2Y, CPI como cambio anual, desempleo, PIB real como crecimiento trimestral anualizado, VIX, spread high yield y dólar amplio; la curva usa DGS1MO a DGS30. Cambio de las series diarias contra hace un mes; de las mensuales y trimestrales, contra el dato anterior. En % se muestra en puntos porcentuales; ningún cambio macro lleva verde o rojo (subir no es bueno ni malo).
- **FRED:** la carga incremental vuelve a pedir 90 días para recoger revisiones (PIB, CPI). Ritmo de 1.5 peticiones/s (90/min de 120). Historia de 5 años en semanal; 1 año en diario; 20 años en semanal.
- **Sectores:** rendimiento total del ETF (con dividendos), con la misma escala divergente del mapa de la lista (±3 % en 1D a ±40 % en 1A).
- **Lista en el dashboard:** las 5 que más suben y bajan en el día (del snapshot) y los eventos de los próximos 60 días.
- **Soportes y resistencias (2.8):** pivotes del rango visible (el extremo de 5 velas a cada lado; las últimas 5 no cuentan), agrupados si están a menos de medio ATR(14) (mínimo 0.2 % del precio). Se muestran las 3 zonas más cercanas de cada lado, prefiriendo las de 2 o más toques. Se calculan sobre las velas del intervalo elegido, así que cambian con el rango y el intervalo.
- **Fibonacci:** 0, 23.6, 38.2, 50, 61.8 y 100 % entre el máximo y el mínimo del rango; desde el máximo si llegó después del mínimo (alza), desde el mínimo si fue al revés.
- **Marcadores:** `GET /chart-events` junta el calendario (reporte exacto), la fecha de presentación del 10-Q/10-K para los trimestres sin reporte en el calendario (que solo tiene historia reciente), dividendos, splits y compras o ventas de insiders en mercado agrupadas por día. Cada evento va en la primera vela con fecha igual o posterior. Por omisión se muestran resultados y splits; los marcadores también se listan en texto.
- **Pendiente de la normalización:** AMD y MRVL reparten la D&A en `OtherDepreciationAndAmortization` + `AmortizationOfIntangibleAssets`, así que no tienen EBITDA. Sumarlas cambia el EBITDA de otras empresas: se revisa con la muestra de validación (5.3) antes de tocar el mapa.
- **Renormalización automática:** `company_profiles.normalization_version` guarda una huella de `concepts.yaml`, `predecessors.yaml` y `NORMALIZATION_CODE_VERSION`. Si no coincide, la ficha y el snapshot vuelven a normalizar con las respuestas guardadas; así un cambio del mapa no requiere `make renormalize`.

### 4.5 Fase 3 — Portafolio, alertas y backtesting

| # | Entregable | Tamaño |
|---|-----------|--------|
| 3.1 | Portafolio: transacciones, posiciones, P&L, asignación, métricas de riesgo y dividendos | L |
| 3.2 | Alertas: bandeja en la app y avisos por Telegram | M |
| 3.3 | Datos point-in-time y backtesting | L |
| 3.4 | Sentimiento de noticias con NLP y Beneish M-Score | M |
| 3.5 | Opcionales: migrar a un VPS, agregar un proveedor de pago | S cada uno |

### 4.5.1 Estado de la fase 3 (2026-12-07)

| # | Estado | Notas |
|---|--------|-------|
| 3.5 | Hecho (2026-12-07) | **VPS: listo, sin migrar.** Procedimiento en [`docs/vps.md`](docs/vps.md): servidor Ubuntu con Docker, acceso solo por Tailscale (`tailscale serve`, HTTPS dentro de tu red, sin puertos públicos), restaurar un respaldo con `make restore`, apagar la copia de WSL y traer los respaldos a la PC. Probado en local como un servidor nuevo (proyecto de Compose aislado con sus propios volúmenes): restaurar el respaldo real tardó 4 s, `make up` aplicó las dos migraciones pendientes y una actualización completa (12 tickers, 338 estados point-in-time, 3,475 titulares) tardó 50 s. Memoria medida: 620 MiB entre los tres contenedores en el pico y ~490 MiB en reposo, después de que el worker devuelve al sistema la memoria de cada job (antes se quedaba con 349 MiB). La app ya no dice «con WSL abierto». **Proveedor de pago: no se contrata por ahora** (ver decisiones); el procedimiento para agregarlo queda descrito. |
| 3.4 | Hecho (2026-12-07) | **M-Score de Beneish** en Ratios: valor, señal contra −1.78, cada índice con su valor, los promedios del estudio y lo que aporta (resalta los que pasan el promedio de las manipuladoras), e historia por año; también en la lista, el screener, la comparación de pares y el backtesting (point-in-time). **Sentimiento de noticias**: un modelo de lenguaje local califica cada titular (positivo, neutral o negativo, con un puntaje de −1 a 1); la tarjeta de noticias muestra el índice de 7 y 30 días, los titulares por día según su tono, el tono de cada titular y cuáles no mencionan a la empresa, con un filtro para ver solo las que sí. El índice de 7 días es columna y filtro de la lista. Revisado con una copia de la base real: el M-Score de las 6 empresas con datos coincide en los 87 años fiscales con un recálculo independiente en pandas (diferencia máx. 9e-16; NVDA −1.15 y DUOL −1.72 con señal); los 3,475 titulares guardados coinciden con una corrida independiente del modelo (mismas etiquetas, puntaje con diferencia máx. 5e-5) y el índice de 7 días de la lista es el mismo de la ficha. En la imagen de Docker, la descarga tarda 7 s y 60 titulares 0.4 s (244 MB de memoria máx.). Vista en claro, oscuro y a 390 px. |
| 3.3 | Hecho (2026-12-06) | Fundamentales point-in-time en `fundamentals_pit` (un estado por fecha de filing, calculado con las respuestas guardadas) y vista `/backtesting`: cruce de medias o screener (presets y filtros guardados) con rebalanceo mensual, trimestral o anual, curva de capital, drawdown, métricas, operaciones y rebalanceos. Revisado con una copia de la base real: el cruce 50/200 de NVDA en 10 años coincide con un recálculo independiente en pandas (diferencia relativa máx. 5e-9); el último estado point-in-time reproduce exactamente los 63 campos fundamentales del snapshot en 10 empresas; en 46 de 617 trimestres los ingresos TTM originales difieren de los reexpresados de hoy y el backtest usa los originales (por ejemplo, la utilidad de AMD de 2017: +$43 M en el 10-K de febrero de 2018 y −$33 M desde el de 2019; los ingresos TTM de BALL a junio de 2023: $14,554 M entonces, $10,600 M hoy). ~2 s por empresa la primera vez; cada backtest, 1 a 3 s. Vista en claro, oscuro y a 390 px. |
| 3.2 | Hecho (2026-12-05) | Vista `/alertas`: bandeja de avisos con contador de no leídos en el menú, formulario (también desde «Crear alerta» en la ficha), reglas con lo que vio cada una en la última revisión, pausa, cambio y borrado, y prueba de Telegram. Cinco tipos: precio, cruce de medias, RSI, score y resultados. Se revisan al final de los jobs y llegan por Telegram en un mensaje por revisión. Revisado con una copia de la base real: los cruces de precio (con el split 10:1 de NVDA), de la SMA 50/200 y del RSI 14 coinciden día por día con un recálculo independiente en pandas y TA-Lib en las 7 acciones de la lista con historia suficiente (42 avisos); vista en claro, oscuro y a 390 px. |
| 3.1 | Hecho (2026-12-03) | Vista `/portafolio` con cuatro pestañas. Posiciones: totales, TWR, TIR, abiertas y cerradas. Análisis: base 100 contra SPY, valor contra aportado, rendimientos por periodo, asignación, riesgo en tres columnas y matriz de correlaciones. Dividendos: recibidos, proyectados, próximos y corrección por pago. Transacciones: captura, importación con vista previa y exportación CSV. Revisado con precios reales y 11 transacciones de ejemplo (con el split 10:1 de NVDA) en claro, oscuro y a 390 px; valor, TWR, TIR y riesgo coinciden con un recálculo independiente en pandas. |

**Decisiones del 3.1:**

- **Solo se guardan transacciones.** Posiciones, efectivo, ganancias y series se recalculan en cada consulta (menos de 0.1 s), así que corregir una operación vieja lo actualiza todo.
- **Alcance:** un solo portafolio, solo USD, sin ventas en corto. Una venta no puede exceder lo que había en esa fecha, tampoco al editar o borrar una compra anterior. Las compras de un día van antes que sus ventas, porque no se captura la hora.
- **Splits:** se captura la cantidad y el precio de ese día y se multiplica por los splits posteriores, porque los precios y dividendos guardados ya vienen ajustados. Si el precio capturado queda a más de 5 % del rango del día, la transacción lleva un aviso (suele ser un precio ya ajustado por splits).
- **Costo promedio**, con las comisiones de compra en el costo y las de venta restadas a la ganancia. No hay lotes (PEPS), así que no sirve como cálculo fiscal.
- **Efectivo:** nunca es negativo. Si una compra supera lo registrado, la diferencia es una aportación implícita de ese día; así se puede usar sin registrar depósitos.
- **Dividendos:** acciones previas a la fecha ex × dividendo por acción, brutos y contados en la fecha ex (el historial no trae la de pago). Uno capturado reemplaza al calculado con la misma fecha, o al de la última fecha ex libre de los 60 días anteriores.
- **Rendimiento:** el TWR diario supone que las aportaciones entran antes de abrir y los retiros salen al cierre, e incluye dividendos, comisiones y el efectivo sin invertir. Con menos de un año no se anualiza ni se calcula la TIR.
- **Riesgo:** 252 sesiones; N/A con menos de 60, y el alfa con menos de un año. «Tu historial» usa el TWR real; «Composición de hoy», los pesos actuales (con efectivo) fijos y rebalanceados cada día. Si una posición no tiene dato en un día, su peso se reparte entre las demás. La beta es diaria de un año y no la semanal de cinco de la ficha.
- **Dividendos proyectados:** cantidad actual × dividendos por acción de los 12 meses previos al último cierre, igual que el yield de la ficha. No supone aumentos.
- **CSV:** importa todo o nada. Un renglón idéntico a una transacción guardada se omite (dos iguales en el mismo archivo son dos operaciones). Las fechas con diagonales se aceptan solo si el archivo deja claro el orden.
- **Jobs:** todos cubren la lista de interés y las posiciones abiertas.
- **Limitaciones:** los ETF no se abren por componentes en la asignación. Las escisiones que el proveedor registra como split (GE en 2024, XLF en 2016) se tratan como split. No se pueden capturar tickers sin precios, por ejemplo deslistados. La fracción que deja un split inverso se cierra registrando su venta.

**Decisiones del 3.2:**

- **Canal:** los avisos siempre quedan en la bandeja de la app; Telegram es opcional (`TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` en `.env`). Un bot de Telegram es gratis, no requiere servidor propio y llega al celular; el correo requiere SMTP y las notificaciones del navegador solo llegan con la app abierta.
- **Cuándo se revisan:** con el cierre, al final de los jobs `precios_macro`, `filings` y `analistas_eventos`, y solo con WSL abierto. No hay alertas intradía (los precios son de cierre, 1.1). El precio compara el cierre sin ajustar; medias y RSI usan el cierre ajustado (con dividendos y splits).
- **Avisan al empezar a cumplirse:** cada regla guarda por ticker si se cumplía en la última sesión revisada y avisa en el paso de no a sí. Se rearma sola cuando la condición deja de cumplirse. Los scores avisan en cada cambio y los resultados cuando aparece una fecha nueva dentro de la ventana (también si la empresa la mueve).
- **Línea base:** al crear, cambiar, reanudar una regla o al entrar un ticker a su grupo, la primera revisión solo registra el estado; lo que ya se cumple ese día no avisa. Un ticker que sale del grupo pierde su estado.
- **Días perdidos:** si WSL estuvo cerrado, la revisión recorre cada sesión desde la última revisada, con un aviso por cruce y su fecha real, y Telegram recibe un solo mensaje con todos (hasta 4,096 caracteres; el resto queda en la app). Un aviso es único por regla, ticker y día.
- **Grupos:** una regla revisa un ticker o un grupo (lista de interés, portafolio o ambos) y sigue sola a los tickers que entran y salen. Precio solo es de un ticker, porque un nivel no tiene sentido para varios. Score y resultados no aplican a ETFs.
- **Splits:** el nivel de precio se guarda como se capturó, con la fecha del último cierre; si después hay un split, se divide entre su factor, igual que en el portafolio.
- **Resultados:** ventana de 7 días por omisión (1 a 60), con la fecha del calendario de Finnhub.
- **Telegram:** texto plano, un mensaje por revisión. Si falla, el job queda `partial` con el error y los avisos sin enviar se reintentan en las siguientes revisiones durante 3 días; después quedan solo en la app. El token nunca se escribe en logs ni en errores. Las fallas de los jobs no se mandan por Telegram: se ven en la app (6.7).
- **Errores:** si la revisión de alertas falla, el job queda `partial` pero conserva lo que descargó.
- **Jobs:** los tickers con alguna alerta activa entran a los jobs igual que los de la lista de interés.
- **Retención:** reglas, estados y avisos no se borran. Borrar una regla conserva sus avisos.

**Decisiones del 3.3:**

- **Point-in-time:** un estado por cada fecha en que la empresa presentó un 10-K o 10-Q (también enmiendas). Para cada fecha se normalizan solo los hechos de `companyfacts` con `filed` hasta ese día, con el mismo código de la ficha, así que una reexpresión posterior no cambia lo que se sabía. Se usa desde la sesión siguiente, porque no se guarda la hora de publicación. Guarda lo que necesitan los ratios del snapshot: el TTM, las métricas TTM, las del último año fiscal (y el margen operativo de los 4 anteriores, para su estabilidad) y el F-Score.
- **Splits:** EPS, dividendos por acción y acciones van en la base de splits actual, igual que los precios ajustados. La versión de cada estado junta la de la normalización, `PIT_CODE_VERSION` y los splits; si cambia, se recalcula.
- **Cuándo se calcula:** solo lo que falta, con las respuestas de la SEC ya guardadas (sin llamarla): el job `filings` lo hace para la lista, el portafolio y las alertas, y un backtest para los tickers de su universo que no lo tengan. La primera vez tarda unos 2 s por empresa.
- **Simulación:** la señal sale con el cierre y se ejecuta en la apertura siguiente, ajustada como el cierre (apertura × cierre ajustado / cierre). Precios ajustados (dividendos reinvertidos), acciones fraccionarias, sin apalancamiento ni cortos. El efectivo rinde el T-bill a 3 meses (DTB3); sin FRED no rinde y se avisa. El costo es un % del monto operado (0.1 % por omisión, hasta 5 %) que sale del mismo dinero. Las operaciones abiertas al final se valúan al último cierre.
- **Cruce de medias:** 100 % en el ticker mientras la SMA rápida está arriba de la lenta (cierre ajustado) y en efectivo si no; mientras la lenta no tiene historia se queda en efectivo y se avisa. Se compara contra comprar y mantener el ticker y contra SPY.
- **Screener:** los mismos filtros y orden del screener (presets o filtros guardados, que se arman en la Lista). Universo: la lista de interés de hoy o hasta 40 tickers. Rebalancea el primer día y al último cierre de cada mes, trimestre o año, en partes iguales, con todos los que pasan o solo los N primeros; si nadie pasa, queda en efectivo. Se compara contra el universo igual ponderado (mismas fechas y costo) y contra SPY.
- **Datos en cada fecha:** precio, rendimientos, técnico y riesgo con la historia hasta esa fecha; fundamentales point-in-time; el ranking Magic Formula se recalcula dentro del universo. El sector, la industria y las etiquetas son los de hoy. Un ticker sin cierre en los últimos 10 días no se evalúa, y los que empiezan a cotizar después entran cuando tienen precio.
- **Métricas:** CAGR (con días / 365.25), volatilidad, Sharpe (contra el T-bill) y máximo drawdown con las funciones de la pestaña Riesgo. Una operación va de la compra a la venta completa de un ticker (ajustar el peso no la cierra); el % de aciertos y la operación promedio cuentan solo las cerradas.
- **Avisos del resultado:** sesgo de supervivencia, sesgo de selección de la lista de interés, historia más corta que el periodo, calentamiento de la SMA, tickers que entran tarde y tickers sin fundamentales (ETF, 20-F).
- **Sin guardar:** los backtests no se guardan; cada corrida usa los datos de ese momento.
- **Límites:** solo largos y en USD, sin impuestos; las empresas que reportan 20-F y los ETF no tienen fundamentales; el universo no incluye empresas deslistadas, y el campo PEG queda N/A como en el snapshot (requiere estimados).

**Decisiones del 3.4:**

- **Modelo de sentimiento:** DistilRoBERTa ajustado con noticias financieras (mrm8488, Apache 2.0), en la versión ONNX cuantizada de Xenova (83 MB), con onnxruntime en CPU: sin servicios externos ni costo por consulta. Se eligió con 2,388 titulares etiquetados que ninguno de los candidatos usó al entrenarse (zeroshot/twitter-financial-news-sentiment, validación), calificados uno por uno:

  | Modelo | Aciertos | F1 macro | Positivo ↔ negativo | ms por titular |
  |--------|----------|----------|---------------------|----------------|
  | **DistilRoBERTa (elegido)** | 77.3 % | 0.725 | 2.0 % | 3.7 |
  | FinBERT (ProsusAI) | 74.9 % | 0.672 | 2.4 % | 7.3 |
  | VADER (diccionario) | 49.4 % | — | 5.2 % | — |

- **Descarga:** la primera vez que hay algo que calificar, de una revisión fija de Hugging Face, a `MODELS_DIR` (en Docker, el volumen `models`); se verifica el SHA-256 de cada archivo y, si no coincide, no se usa. Con `NEWS_SENTIMENT=false` o sin descarga, las noticias se muestran sin calificar y la tarjeta lo dice.
- **Telemetría:** onnxruntime 1.32 trae activada en Linux la telemetría de Microsoft; la app la apaga (`ORT_DISABLE_TELEMETRY=1` antes de importarlo, y en la imagen).
- **Uno por uno:** la cuantización dinámica calcula su escala con todo el lote, así que en lote la calificación de un titular cambiaba según los que iban con él (en 400 titulares reales, 22 cambiaban de etiqueta). Calificar de uno en uno es determinista y sigue siendo rápido.
- **Qué se califica:** solo el titular (el resumen de Finnhub suele venir cortado o ser genérico), una vez, al descargarlo (job `analistas_eventos` o al abrir la ficha). Cada calificación guarda el modelo y la versión del método; si cambian, se vuelve a calificar lo guardado (90 días).
- **Memoria:** el modelo se carga para cada lote (0.1 s) y se libera al terminar, para no ocupar ~100 MB en la API ni en el worker entre una revisión y otra (desde el 3.5 la memoria se devuelve al sistema; queda la librería de onnxruntime, ~40 MB). La imagen crece 114 MB (onnxruntime y tokenizers).
- **Relevancia:** Finnhub asigna a un ticker muchas notas que no hablan de él (en NVDA, 475 de 1,113 en 30 días lo mencionan). El índice cuenta solo los titulares que mencionan a la empresa: el ticker (con mayúsculas, sin buscar los de una letra) o su nombre sin sufijos legales («NVIDIA», «Exxon Mobil», «Exxon»), más los de `config/news_aliases.yaml` (Google, Facebook, Berkshire). La tarjeta muestra todas, marca las que no la mencionan y puede filtrarlas.
- **Índice:** promedio del puntaje P(positivo) − P(negativo) de los titulares que la mencionan; N/A con menos de 3. Ventanas de 7 y 30 días que terminan hoy, con los días en hora de Nueva York. Las barras por día empiezan en el primer día con noticias guardadas.
- **En la lista:** índice de 7 días y titulares que la mencionan, calculados al actualizar la foto (versión 5 del snapshot). No aplica a ETF.
- **Fuera del backtesting:** las noticias se guardan 90 días, así que no hay historia; un backtest que filtra u ordena por sentimiento se rechaza con el motivo.
- **Limitaciones del modelo:** califica el tono del titular, no a la empresa: «Broadcom Stocks Fall 3.75% Two Days Before a $21.7 Billion AI Test» sale negativo aunque se publique en la ficha de NVDA (por eso el filtro de menciones), y un titular sobre una caída del sector que la menciona cuenta como negativo para ella. Está entrenado en inglés.
- **M-Score de Beneish:** las 8 variables del estudio de 1999 con el último año fiscal contra el anterior. AQI usa la definición original, 1 − (activo circulante + PP&E neto) / activo total; DEPI usa depreciación y amortización; LVGI suma deuda de largo plazo (0 si no hay) y pasivo circulante; TATA = (utilidad neta − flujo operativo) / activo total. Si faltan datos para un índice se usa 1 (neutral), como en la práctica habitual, hasta 2 índices y se avisa en la tabla; SGI y TATA son obligatorios. N/A para bancos y aseguradoras (sus estados no tienen esas partidas), ETF y emisores 20-F. Umbral −1.78 (el del modelo de 8 variables; −2.22 es el de 5 variables).
- **Promedios de referencia:** cada índice se muestra junto al promedio de las empresas típicas y de las manipuladoras del estudio, y se resalta cuando un índice con peso positivo pasa el de las manipuladoras.
- **Versiones:** el M-Score se guarda en `scores` junto al F-Score y la Z (se calcula para lo ya guardado al pedirlo); el point-in-time sube a `PIT_CODE_VERSION = 2` para incluirlo y el snapshot a la versión 5.

**Decisiones del 3.5:**

- **VPS listo, no migrado.** Rentar el servidor requiere una cuenta y un pago tuyos. Conviene migrar si molesta abrir WSL para que corran los jobs y las alertas, o para abrir la app desde el celular.
- **Acceso solo por Tailscale.** `tailscale serve` publica la app con HTTPS solo para tus dispositivos; ufw cierra todo lo que no llegue por Tailscale y Compose sigue publicando en `127.0.0.1` (Docker se salta ufw con puertos en `0.0.0.0`). Se descartó exponerla a internet con dominio y HTTPS: la app no tiene usuarios ni contraseñas, y agregarlos no se justifica para una persona. `ALLOWED_HOSTS` lleva el nombre de Tailscale del servidor.
- **Servidor recomendado:** Ubuntu 24.04 x86_64 con 2 GB de RAM, 1–2 vCPU y 20 GB de disco (~US$5–10/mes). Con 1 GB funciona con 2 GB de swap. ARM no está probado.
- **Memoria:** el worker se quedaba con la memoria de su job más pesado (glibc la conserva). Ahora, después de cada job y de cada lote de sentimiento, llama a `malloc_trim` (`core/memory.py`): en la misma actualización completa, el pico del worker bajó de 390 a 296 MiB y el reposo de 349 a 170 MiB.
- **Una sola copia activa:** al migrar se apaga la de WSL (`make down`). Con las dos, cada job corre dos veces y las alertas de Telegram llegan repetidas.
- **Respaldos:** el job semanal escribe en el volumen y en `/srv/s15-respaldos` del servidor; la copia fuera se trae a la PC con `rsync` por Tailscale al menos una vez al mes, y conviene activar los snapshots del proveedor.
- **Textos de la app:** «mientras la app está encendida» en lugar de «con WSL abierto», que valen para los dos casos.
- **Proveedor de pago: no se contrata por ahora.** Con la base real: en la bitácora (23-nov a 7-dic), 267 llamadas a yfinance y 189 a Finnhub, sin un solo error (los 88 errores de la SEC fueron de red, con WSL sin conexión). Las 8 acciones de la lista tienen precio objetivo, estimados, propiedad y short interest. Los únicos huecos son fundamentales: ASML reporta 20-F (estados IFRS) y ANT todavía no presenta un 10-Q o 10-K con XBRL (se llenará sola con el primero). FMP Starter (~US$29/mes) cubriría a ASML, pero eso exige integrar estados IFRS a la normalización y al point-in-time: un entregable L, no S.
- **Sin adaptador a ciegas.** FMP no tiene key de prueba (responde 401) y la definición de terminado pide revisar con datos reales, así que no se escribe un adaptador que no se puede validar. Se reconsidera si: (1) yfinance falla varios días seguidos en Estado de datos; entonces conviene primero un respaldo gratuito de precios (Tiingo, con key gratis, da precios diarios con dividendos y splits), o (2) se quieren fundamentales de emisores 20-F; entonces, FMP. Agregarlo sigue siendo lo que dice 2.4: adaptador en `providers/`, su fábrica en `registry.py`, su lugar en `config/providers.yaml`, su key en `.env` y su cobertura en `scripts/provider_coverage.py`.

### 4.5.2 Después de la fase 3

Mejoras pedidas después de cerrar la fase 3 (la fase 3 queda como estaba).

| # | Entregable | Estado | Notas |
|---|-----------|--------|-------|
| M1 | Cotizaciones de la lista durante la sesión, con intervalo elegible | Hecho (2026-12-07) | Job `cotizaciones`: con el mercado abierto pide el precio del momento de cada ticker de la lista (yfinance, `history(period="1d")`: precio y hora de la última operación, más apertura, máximo, mínimo y volumen del día) y recalcula su snapshot con esa cotización como barra provisional del día. Horarios en punto (cada hora: 10:00 … 15:00) y uno al cierre + 5 min; respeta feriados y cierres anticipados. En la lista, el selector «Precios con el mercado abierto» (cada 15 min, 30 min, 1 h —por omisión—, 2 h o solo al cierre) se guarda en `app_settings` y el worker lo aplica en su siguiente ciclo; dice si el mercado está abierto y cuándo es la siguiente. El encabezado dice de qué hora son los precios, la lista se recarga sola cuando termina un job y el dashboard toma el mismo precio para las que más suben y bajan. Revisado con una copia de la base real (12 tickers): las 12 cotizaciones de las 16:00 tardaron 17 s y el cambio del día coincide con el que da Yahoo (`chartPreviousClose`); a las 16:55, el job trajo el cierre oficial en su lugar y la lista pasó a él. Vista en claro, oscuro y a 390 px. |

| M2 | Vistas Día y Semana en la lista | Hecho (2026-12-07) | Junto a Tabla y Mapa, una gráfica por ticker con su precio cada 15 min en la última sesión (Día) o en las últimas 5 (Semana), en % contra el cierre anterior al rango (línea punteada), con un punto en la última actualización, líneas en cada hora (Día) o en cada sesión (Semana) y escala propia. Respetan los filtros y el orden del screener. La consulta del job `cotizaciones` pasa a `history(period="5d", interval="15m")`: trae la cotización (metadato `regularMarket*`) y las barras en una sola llamada, que se guardan en `intraday_bars` (`GET /api/watchlist/intraday?range=1D\|1S`). Después del cierre, si las barras del día se bajaron antes de que terminara la sesión, se piden una vez más. Revisado con una copia de la base real (12 tickers): ruta del cierre en 35 s (12 cierres + 12 descargas intradía, 130 barras por ticker); una segunda corrida no hizo llamadas; el cambio de la vista Día es idéntico al de la tabla en los 12, la última barra queda a menos de 0.13 % del cierre oficial y la base de la Semana de NVDA (152.55) coincide con el `chartPreviousClose` de Yahoo. Vista en claro, oscuro y a 390 px. |
| M3 | Rangos 1D y 1S en la ficha (Resumen y Gráfica) | Hecho (2026-12-08) | `GET /prices?range=1D\|1S` devuelve las barras de 15 min (con su hora; `bar_minutes = 15`, sin ajustar) y calcula los indicadores, niveles y paneles sobre todas las guardadas, para que calienten con las sesiones anteriores; las señales siguen con datos diarios. Sirve para cualquier ticker: si la última descarga es anterior al último horario de cotizaciones (intervalo de la lista; con «solo al cierre», cada hora) se pide una vez, así un ticker de la lista casi nunca cuesta otra llamada. La gráfica usa la hora de Nueva York como eje (las noches y los fines de semana no ocupan espacio); en estos rangos se desactivan el intervalo, los eventos y el volumen (ver la decisión). Revisado con una copia de la base real fuera de horario: AAPL (fuera de la lista) y NVDA tardan 1.9 a 2.8 s la primera vez (cierre del día + barras) y 50 a 80 ms después, sin llamadas nuevas; la última barra queda a menos de 0.11 % del cierre oficial. Vista en claro, oscuro y a 390 px. |

**Decisiones de M1:**

- **Capa aparte del cierre.** La cotización y su snapshot viven en `intraday_quotes`, no en `prices_daily` ni en `metrics_snapshot`: la ficha, el backtesting, el portafolio y las alertas siguen con cierres, y las alertas no se revisan con cotizaciones (3.2). La lista usa la foto de la cotización solo si es de una sesión posterior a su último cierre guardado; cuando el job de precios guarda el cierre, vuelve sola a la de cierre.
- **Todo lo que depende del precio se recalcula:** precio, cambio del día, rendimientos, técnico (RSI, SMA 200, MACD), riesgo y múltiplos (P/E, market cap, yield, Z de Altman). La barra provisional usa el precio como cierre ajustado (no hay dividendos posteriores); la beta usa solo días con dato del benchmark, así que el día en curso no entra.
- **Después del cierre publicado** (16:30), el job no pide cotización: si falta el cierre de la sesión, lo descarga y recalcula la foto de cierre, adelantando lo del job de las 18:30. Antes de la primera operación del día Yahoo repite el último cierre y el job no cambia nada.
- **Intervalos:** 15 min como mínimo para no arriesgar un bloqueo de Yahoo, que dejaría sin precios también al job diario. Algo más frecuente, o en tiempo real, pide otro proveedor de precios.
- **Solo la lista de interés.** El portafolio y los tickers con alertas siguen con el cierre; se pueden sumar si hace falta.
- **Bug corregido:** `refresh_prices` guardaba la barra de la sesión en curso que Yahoo trae con el mercado abierto (por ejemplo, al abrir la ficha de un ticker nuevo a media sesión), y el job de la tarde la daba por el cierre. En la base real quedaban 8 barras así, del 1-dic a las 10:07, de pares cargados bajo demanda (TXN 291.41 contra un cierre de 295.00); se corrigen solas la próxima vez que se abre su ficha, porque la carga incremental vuelve a pedir los últimos 15 días.

**Decisiones de M3:**

- **Sin volumen de 15 min.** Al revisar el «Vol» del Resumen (2026-12-08): de 1M en adelante es el volumen del día (o de la semana o el mes) y en 1D y 1S era el de una barra de 15 min, así que cambiaba de escala al cambiar de rango. Además, el volumen de 15 min de Yahoo no es confiable: en 8 tickers y 5 sesiones sus barras sumaron de 0.42 a 2.79 veces el volumen diario, con barras sueltas de hasta 92 % del día (NVDA el 8-dic: 274 M en la barra de las 10:30 contra 230 M en todo el día; el 7-dic sumó 454 M en barras de 15 min, 302 M en las de 60 min y 330 M en la diaria). Por eso en 1D y 1S no se muestran el volumen, su panel ni el OBV, y el encabezado dice el tramo de la barra (15:45–16:00). El volumen del día de la cotización sale solo del metadato (`regularMarketVolume`), que sí coincide con la barra diaria; ya no se arma sumando barras.

### 4.6 Dependencias clave

- **1.3 (normalización XBRL)** es el entregable de mayor riesgo: de él dependen los módulos D, F, G, H e I. Por eso el spike 0.6 va antes.
- **2.1 (lista de interés + worker)** habilita el screener (2.2), el dashboard (2.7) y las alertas (3.2).
- **2.5 (Finnhub)** habilita sentimiento y eventos (2.6).
- **3.3 (backtesting)** necesita que la normalización guarde `filed` desde la fase 1 (ya previsto en 1.3).

### 4.7 Definición de terminado (cada entregable)

- Pruebas nuevas pasando y CI en verde.
- Todo cálculo nuevo tiene una prueba de referencia (sección 5).
- Endpoints documentados en OpenAPI.
- `PLAN.md` actualizado si cambió alguna decisión.

### 4.8 Riesgos

| Riesgo | Impacto | Mitigación |
|--------|---------|-----------|
| yfinance se rompe o bloquea | Sin precios | Alpaca y Tiingo están en `providers.yaml` como respaldo, pero aún sin adaptador (4.3.1): escribirlo es lo primero si yfinance falla. Mientras, Estado de datos marca los precios atrasados |
| Cambian los límites o la cobertura de un plan gratuito | Faltan datos | Proveedores intercambiables, vista Estado de datos, opción de pago |
| La normalización XBRL es más compleja de lo previsto | Retrasa la fase 1 | Spike 0.6, muestra de validación, FMP como respaldo de fundamentales |
| El alcance crece sobre la marcha | Retrasos | Fases cerradas; las ideas nuevas van a la fase 3 o a una lista de pendientes |

### 4.9 Decisiones de la sección 4

| Pregunta | Decisión |
|----------|----------|
| Fechas en el roadmap | Sin fechas: solo orden de entregables y tamaño relativo (S/M/L), que se recalibra al terminar la fase 0 |

---

## 5. Pruebas y validación de cálculos

### 5.1 Niveles de prueba

| Nivel | Qué cubre | Herramienta | Cuándo corre |
|-------|-----------|-------------|--------------|
| Unitarias | Fórmulas con datos pequeños y resultado conocido (CAGR, Sharpe, drawdown, DCF calculado a mano) | pytest | Cada push (CI) |
| Referencia | Indicadores técnicos vs. TA-Lib | pytest + TA-Lib (solo en desarrollo) | CI |
| Golden de normalización | `companyfacts` congelados de la muestra → estados financieros esperados, verificados a mano contra los 10-K | pytest + fixtures | CI |
| Proveedores | Parseo y manejo de errores (429, respuesta vacía, formato inesperado) con respuestas grabadas | pytest-recording | CI |
| API | Endpoints contra una base PostgreSQL de prueba | pytest + TestClient + Postgres en Docker | CI |
| Frontend | Formato de números y lógica de componentes clave | Vitest | CI |
| Extremo a extremo *(opcional)* | Buscar ticker → ver pestañas; agregar a la lista → screener | Playwright | Antes de cerrar cada fase |
| Humo contra APIs reales | Que cada proveedor siga respondiendo con el formato esperado | Job semanal del worker | Semanal; el resultado aparece en Estado de datos |

En CI nunca se llama a APIs reales.

### 5.2 Validación contra fuentes externas

- **Estados financieros:** ingresos, utilidad neta, EPS diluido, CFO, CapEx, activo total y capital contable de la muestra, contra los 10-K/10-Q originales.
- **Ratios:** contra un sitio financiero público. Si una diferencia supera la tolerancia, se revisa y se documenta cuando se debe a una definición distinta (ej. EV con o sin arrendamientos).
- **Beta y volatilidad:** contra Yahoo Finance, con tolerancia amplia porque la metodología varía.
- **Indicadores técnicos:** contra TA-Lib, más una revisión visual en una plataforma de gráficas.

### 5.3 Muestra de validación

| Empresa | Qué prueba |
|---------|-----------|
| Apple (AAPL) | Año fiscal que cierra en septiembre; recompras grandes |
| Microsoft (MSFT) | Año fiscal que cierra en junio |
| NVIDIA (NVDA) | Año fiscal que cierra en enero; split 10:1 en 2024 |
| Walmart (WMT) | Año fiscal que cierra en enero; split 3:1 en 2024 |
| Amazon (AMZN) | Sin dividendos; split 20:1 en 2022 |
| Coca-Cola (KO) | Dividendos estables (payout, DDM) |
| JPMorgan (JPM) | Banco: los ratios que no aplican deben salir N/A |
| Exxon Mobil (XOM) | Ciclo de commodities, capital intensivo |
| McDonald's (MCD) | Capital contable negativo: ROE y P/B N/A |
| Rivian (RIVN) | Empresa con pérdidas: EPS negativo, P/E y EV/EBITDA N/A (elegida en el spike 0.6) |
| CoreWeave (CRWV) | IPO de mar-2025: historial corto, beta N/A (< 2 años), deuda con tags propios en 2026 (elegida en el spike 0.6) |
| Taiwan Semiconductor (TSM) | ADR que reporta 20-F: fundamentales no disponibles; precio y riesgo normales |

### 5.4 Tolerancias

| Comparación | Tolerancia |
|-------------|-----------|
| Estados financieros vs. 10-K/10-Q | Exacto, salvo redondeo a la unidad reportada |
| Indicadores vs. TA-Lib | 1e-6, después del periodo de calentamiento |
| DCF y fórmulas vs. cálculo a mano | 1e-6 |
| Ratios vs. sitio externo | ±2 %, o diferencia documentada |
| Beta vs. Yahoo Finance | ±0.15 |
| Volatilidad anualizada vs. Yahoo Finance | ±2 puntos porcentuales |

### 5.5 Casos borde con prueba obligatoria

- EPS ≤ 0 → P/E y PEG = N/A, con el motivo.
- Capital contable ≤ 0 → ROE y P/B = N/A.
- Denominador cero o faltante en cualquier ratio → N/A; nunca infinito ni error.
- Historial más corto que la ventana (SMA200 con 150 días, CAGR a 5 años con 3 años de datos) → N/A.
- Split o dividendo nuevo → la serie de precios se recarga y queda continua.
- Año fiscal no calendario y cambio de año fiscal.
- Q4 derivado y flujo de efectivo acumulado de los 10-Q.
- Un filing enmendado (10-K/A) reemplaza los valores.
- Tag XBRL no mapeado → concepto vacío y registro en `data_issues`, sin romper la ficha.
- Emisor que reporta 20-F → pestañas de fundamentales con el aviso "no disponibles (reporta 20-F)"; Resumen, Gráfica y Riesgo funcionan normal.
- Proveedor caído → se usa el respaldo; si todos fallan, se muestran los últimos datos guardados con su fecha.
- Día feriado → el job no corre y no marca error.

### 5.6 Controles de calidad en producción

Corren en cada carga. Los resultados van a `data_issues` y a la vista Estado de datos.

- **Precios:** `high ≥ máx(open, close)`, `low ≤ mín(open, close)`, precios > 0, volumen ≥ 0, días hábiles faltantes según el calendario de NYSE, y saltos diarios > 50 % sin split registrado.
- **Fundamentales:** `activo total ≈ pasivo total + capital contable` (±1 %), periodos duplicados o faltantes, cambios de signo inesperados.
- **Frescura:** datos de la lista de interés con más de 1 día hábil de atraso.

### 5.7 Cobertura de pruebas

- `analytics/` y `normalization/`: ≥ 90 %.
- Resto del backend: ≥ 75 %.
- Frontend: la lógica (formato, transformaciones) cubierta; los componentes visuales sin meta de cobertura.

---

## 6. Despliegue y operación

### 6.1 Entornos

| Entorno | Cómo corre | Uso |
|---------|-----------|-----|
| Desarrollo | `db` en Docker; `api` con recarga automática y `worker` desde la terminal; frontend con el servidor de Vite | Programar |
| Uso diario (local) | `docker compose up -d` con los 3 servicios; `api` sirve el frontend compilado | Usar la app |
| Nube *(opcional, etapa 2)* | El mismo `docker-compose.yml` en un VPS | Si se decide más adelante |

Desarrollo y uso diario usan bases de datos separadas, para no mezclar datos de prueba con los reales.

### 6.2 Servicios de Docker Compose

| Servicio | Imagen | Detalles |
|----------|--------|----------|
| `db` | PostgreSQL oficial | Volumen persistente, healthcheck, puerto expuesto solo en `localhost` |
| `api` | Imagen propia (backend + frontend compilado) | Aplica migraciones al arrancar (`alembic upgrade head`), espera a que `db` esté sana, `restart: unless-stopped` |
| `worker` | La misma imagen que `api`, con otro comando | Jobs programados, `restart: unless-stopped` |

`api` y `worker` comparten el volumen `models`, donde se descarga una vez el modelo de sentimiento (83 MB, 3.4). No se respalda: se vuelve a descargar si falta.

La imagen se construye en dos etapas: una de Node compila el frontend y otra de Python copia ese resultado junto con el backend. Un `Makefile` agrupa los comandos comunes: `up`, `down`, `logs`, `backup`, `restore`, `test`.

### 6.3 Docker en WSL

El job diario necesita que los contenedores estén corriendo a las 18:30 de Nueva York; las dos opciones difieren justo en eso:

| Opción | Ventaja | Desventaja |
|--------|---------|------------|
| Docker Desktop (Windows, con integración WSL) | Arranca con Windows y mantiene los contenedores activos mientras la computadora esté encendida | Más pesado; corre como aplicación de Windows |
| Docker Engine dentro de WSL (con systemd, que ya está activo) | Ligero; todo vive en Linux | WSL se apaga cuando no hay terminales abiertas (comprobado en 0.2); el job se recupera al volver a abrirlo |

**Decisión: Docker Engine dentro de WSL, y WSL se abre a mano cuando se quiere usar la app.**
1. El servicio `docker` está activado con systemd: arranca junto con WSL y levanta los contenedores que tienen `restart: unless-stopped`.
2. No se cambia la inactividad de WSL ni se agrega una tarea de inicio en Windows. Con todo cerrado, WSL se apaga y los contenedores también.
3. Si WSL está cerrado a la hora de un job, la recuperación del worker (2.3) lo corre en cuanto WSL vuelve a arrancar, una sola vez aunque se hayan perdido varios horarios. Este es el caso normal, no un último recurso. También está el botón "Actualizar ahora".

**Prueba del 2026-11-22 (entregable 0.2):** sin `.wslconfig`, es decir, con la configuración por defecto, WSL se apagó en cuanto se cerraron todas las terminales. Al volver a abrirlo, Docker arrancó solo y el contenedor de prueba se levantó unos 30 s después.

**Si más adelante se quiere que el job corra sin abrir WSL** (no probado): `instanceIdleTimeout=-1` en la sección `[general]` de `C:\Users\<usuario>\.wslconfig` mantiene la distro encendida, y un acceso directo en la carpeta de Inicio de Windows a `conhost.exe --headless wsl.exe -d Ubuntu-24.04 --exec /bin/true` la enciende al iniciar sesión. El cambio de `.wslconfig` se aplica después de un `wsl --shutdown`.

### 6.4 Configuración

- `.env` (fuera de git): `DATABASE_URL`, API keys, `SEC_USER_AGENT`, zona horaria de los jobs, `BACKUP_COPY_DIR` (carpeta de Windows para la copia de respaldos), `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` (opcionales, 3.2), `NEWS_SENTIMENT` y `MODELS_DIR` (sentimiento de noticias, 3.4).
- `config/news_aliases.yaml`: otros nombres con los que los titulares mencionan a una empresa (Google, Facebook), 3.4.
- `config/providers.yaml`: prioridad de proveedores (2.4).
- `normalization/concepts.yaml`: mapa XBRL (3.5).
- Settings con pydantic-settings. Si falta una variable obligatoria, la app no arranca y lo dice con un mensaje claro.

### 6.5 Respaldos y restauración

- Job semanal con `pg_dump` comprimido; se conservan los últimos 8.
- Lo crítico son los datos del usuario (lista, filtros, escenarios y, en fase 3, portafolio). Los datos de mercado se pueden volver a descargar.
- La restauración (`pg_restore`) queda documentada en el README y se prueba una vez al cerrar la fase 1.
- **Copia fuera de WSL:** cada respaldo se copia también a una carpeta de Windows (`BACKUP_COPY_DIR`, montada como volumen en el `worker`). Si esa carpeta se sincroniza con un servicio en la nube, como OneDrive, los respaldos quedan también fuera de la computadora.
- **Dónde quedan (2026-12-01):** el automático en el volumen `backups` del worker y en `BACKUP_COPY_DIR` (`C:\Users\<usuario>\Documents\Project\S15-DATA`); el manual (`make backup`) en `backups/` del repo. En los dos lugares automáticos se conservan los últimos 8.

### 6.6 Actualizar la aplicación

```bash
make backup               # respaldo antes de actualizar
git pull
docker compose build
docker compose up -d      # las migraciones se aplican al arrancar
```

**Para revertir:** volver al commit anterior y reconstruir. Si la migración cambió el esquema, `alembic downgrade` o restaurar el respaldo previo.

### 6.7 Monitoreo

- Vista Estado de datos (2.11).
- Aviso visible en la app si el último job falló o los datos de la lista están atrasados.
- Logs con `docker compose logs api worker`, con rotación por tamaño configurada en Docker.
- Notificaciones fuera de la app: solo las alertas, por Telegram (3.2). Las fallas de los jobs no se notifican fuera de la app: se ven en el aviso y en Estado de datos.

### 6.8 Mantenimiento

| Tarea | Frecuencia |
|-------|-----------|
| Revisar Estado de datos | Semanal, o cuando aparezca el aviso |
| Actualizar dependencias (Dependabot en GitHub) | Mensual |
| Revisar límites y cambios de los proveedores | Trimestral, o cuando falle la prueba de humo semanal |
| Probar la restauración de un respaldo | Semestral |

### 6.9 Guía de incidentes

| Síntoma | Causa probable | Acción |
|---------|---------------|--------|
| Los precios no se actualizan; yfinance devuelve 429 o vacío | Bloqueo o cambio en Yahoo | Revisar la versión de yfinance. Alpaca y Tiingo aún no tienen adaptador: hay que escribirlo antes de subirlos en `providers.yaml` (4.8) |
| No llegan las alertas a Telegram | Token o chat id inválidos, o el bot no tiene chat abierto | En Alertas, «Mandar mensaje de prueba» muestra el error de Telegram; el job queda `partial` con el mismo mensaje |
| La SEC responde 403 | Falta o es inválido el `User-Agent` | Revisar `SEC_USER_AGENT` en `.env` |
| El job no corrió | Computadora apagada o WSL cerrado | Abrir WSL: Docker arranca solo y el worker corre los jobs pendientes; o usar "Actualizar ahora" |
| Un concepto financiero sale vacío | Tag XBRL no mapeado | Revisar `data_issues`, agregar el tag a `concepts.yaml` y reprocesar desde `raw_responses` |
| La base de datos crece de más | No se está aplicando la retención | Revisar el job de mantenimiento y la retención (3.2) |

### 6.10 Costos

| Concepto | Costo |
|----------|-------|
| APIs en plan gratuito | $0 |
| Repositorio privado en GitHub | $0 |
| Docker Engine | $0 |
| *Opcional:* VPS | ~US$5–10/mes |
| *Opcional:* FMP Starter | ~US$29/mes |

### 6.11 Migración a la nube (si se decide)

Procedimiento completo y probado en [`docs/vps.md`](docs/vps.md) (3.5):

1. Crear un VPS Ubuntu 24.04 (2 GB de RAM) e instalar Docker y Tailscale; cerrar con ufw todo lo que no llegue por Tailscale.
2. Clonar el repo, copiar `.env` y poner en él el nombre de Tailscale (`ALLOWED_HOSTS`) y la carpeta de respaldos (`BACKUP_COPY_DIR`).
3. Restaurar el último respaldo (`make restore`) y arrancar (`make up`).
4. Publicar la app en la red de Tailscale (`tailscale serve --bg 8000`).
5. Apagar la copia de WSL (`make down`).
6. Traer los respaldos a la PC con `rsync` al menos una vez al mes.

### 6.12 Decisiones de la sección 6

| Pregunta | Decisión |
|----------|----------|
| Docker Desktop o Docker Engine en WSL | Docker Engine en WSL, activado con systemd para que arranque junto con WSL (6.3) |
| Mantener WSL encendido sin terminales abiertas | No (2026-11-22). WSL se abre a mano; si está cerrado a la hora de un job, el worker lo recupera al arrancar (2.3) |
| Copia de respaldos fuera de WSL | Copia automática a una carpeta de Windows (6.5) |
| Migrar a un VPS | Listo y probado en local, sin migrar (2026-12-07, 3.5): acceso solo por Tailscale, 2 GB de RAM, [`docs/vps.md`](docs/vps.md) |

Sin preguntas abiertas en esta sección.

---

## Anexo A — Cobertura confirmada de las fuentes (spike 0.5, 2026-12-01)

Probado con las keys reales y `backend/scripts/provider_coverage.py` sobre AAPL, ASML (20-F), JPM (banco) e IAU (ETF).

| Dato | Fuente | Plan gratuito | Notas |
|------|--------|---------------|-------|
| Precios, dividendos, splits, tipo de instrumento | yfinance (historial) | Sí | `instrumentType` distingue acción, ETF y fondo |
| Estados financieros, perfil SEC, filings | SEC EDGAR | Sí | Sin key; `User-Agent` con contacto |
| Industria, país, fecha de IPO | Finnhub `/stock/profile2` | Sí | Vacío para ETFs |
| Pares | Finnhub `/stock/peers` | Sí | ~10 de la misma industria; incluye al propio ticker |
| Recomendaciones mensuales | Finnhub `/stock/recommendation` | Sí | Últimos 4 meses |
| Sorpresas de EPS | Finnhub `/stock/earnings` | Sí | Solo los últimos 4 trimestres (`limit` no amplía) |
| Calendario de reportes | Finnhub `/calendar/earnings` | Sí | Por ticker; sin `symbol` se corta en 1,500 eventos. Historia de ~1 mes |
| Insiders (Formulario 4) | Finnhub `/stock/insider-transactions` | Sí | Sin cargo de la persona; 0 para emisores 20-F |
| Noticias | Finnhub `/company-news` | Sí | ~250 por mes para AAPL |
| Métricas básicas, estados "as reported" | Finnhub `/stock/metric`, `/stock/financials-reported` | Sí | No se usan: la SEC ya da lo mismo. Sin datos para ASML (20-F) |
| Precio objetivo | yfinance (`analyst_price_targets`) | Sí | En Finnhub `/stock/price-target` es de pago (403) |
| Estimados y revisiones | yfinance (`earnings_estimate`, `revenue_estimate`, `eps_trend`, `eps_revisions`) | Sí | En Finnhub es de pago (403) |
| Institucionales | yfinance (`institutional_holders`, `major_holders`) | Sí | Top 10; en Finnhub es de pago |
| Short interest | yfinance (`info`: `sharesShort`, `shortPercentOfFloat`, `shortRatio`) | Sí | Solo el último dato: la historia se acumula; en Finnhub es de pago |
| Fechas de dividendo | yfinance (`calendar`) | Sí | En Finnhub `/stock/dividend` es de pago |
| Macro (18 series de 1.14 y `DTB3`) | FRED | Sí | `BAMLH0A0HYM2` solo trae los últimos 3 años (licencia de ICE) |
| Respaldo de precios | Alpaca / Tiingo | — | Sin key ni adaptador; no se probaron |
| Perfil de ETF, upgrades/downgrades | Finnhub | No | 403 en el plan gratuito; no se usan |

Límites publicados (revisar en la página oficial antes de cambiar algo):

| Fuente | Límite del plan gratuito |
|--------|--------------------------|
| SEC EDGAR | 10 peticiones/s; `User-Agent` con contacto obligatorio |
| yfinance (no oficial) | Sin límites publicados; errores 429 frecuentes; puede romperse |
| Finnhub | 60 peticiones/min (30/s), principalmente EUA |
| FRED | 120 peticiones/min |
| Alpaca | 200 peticiones/min, historia desde 2016, feed IEX |
| Tiingo | 50/hora, 1,000/día |
| Financial Modeling Prep | 250 peticiones/día (respaldo de pago opcional) |

## Referencias

- [Piotroski F-Score — Wikipedia](https://en.wikipedia.org/wiki/Piotroski_F-score) · [YCharts](https://ycharts.com/glossary/terms/piotroski_f_score)
- [Altman Z-Score — Wikipedia](https://en.wikipedia.org/wiki/Altman_Z-score) · [Wall Street Prep](https://www.wallstreetprep.com/knowledge/altman-z-score)
- [Indicadores técnicos — Britannica](https://www.britannica.com/money/technical-indicator-types)
- [Categorías de ratios financieros — NISM](https://www.nism.ac.in/2023/12/financial-ratios/)
- [EDGAR APIs — SEC](https://www.sec.gov/page/sec-api-documentation)
- [Finnhub — precios y planes](https://finnhub.io/pricing)
