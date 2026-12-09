# S15 · Análisis de acciones

Herramienta personal para analizar acciones de EUA (NYSE y NASDAQ) desde el navegador. Junta en una sola ficha el análisis técnico, los estados financieros, los ratios, la valoración y el riesgo de cualquier empresa, vigila una lista de interés que se actualiza sola, sigue tu portafolio y prueba estrategias con datos históricos.

- **Datos gratuitos y públicos:** precios de Yahoo Finance (yfinance), estados financieros de la SEC (XBRL de los 10-K y 10-Q) y tasas de la Reserva Federal (FRED).
- **Cierre diario, y la lista durante la sesión:** la ficha y los análisis usan cierres; los precios de la lista de interés se actualizan con el mercado abierto (cada hora por omisión). Sin tiempo real.
- **Uso personal:** corre en tu computadora con Docker, sin cuentas ni login. Es un apoyo para decidir y no ejecuta operaciones.

![Ficha de NVIDIA: precio, indicadores clave y señales](docs/img/ficha-resumen.png)

El diseño completo, las decisiones y el roadmap están en [`PLAN.md`](PLAN.md).

---

## Inicio rápido

Esta sección es para quien llega por primera vez: en unos 10 minutos tienes la app corriendo en <http://localhost:8000>.

### 1. Requisitos

| Necesitas | Notas |
|-----------|-------|
| **Docker** con Compose v2 | En Windows, Docker Engine dentro de WSL 2 (Ubuntu), que es lo que se usa aquí (ver PLAN.md 6.3). Docker Desktop también funciona. Comprueba con `docker compose version` |
| **git** y **make** | `make` es opcional: cada comando equivale a uno de `docker compose` (ver el `Makefile`) |

No hace falta instalar Python, Node ni PostgreSQL: todo corre dentro de los contenedores.

### 2. Descargar y configurar

```bash
git clone https://github.com/<usuario>/S15.git ~/projects/S15
cd ~/projects/S15
cp .env.example .env
```

Abre `.env` con cualquier editor y completa estas variables:

| Variable | ¿Hace falta? | Para qué sirve | Si la dejas vacía |
|----------|--------------|----------------|-------------------|
| `POSTGRES_PASSWORD` | **Sí, cámbiala** | Contraseña de la base de datos. Pon la misma en `DATABASE_URL`, que solo se usa en desarrollo | — |
| `SEC_USER_AGENT` | **Muy recomendable** | La SEC exige identificarse con nombre y correo, ej. `Ana Pérez ana@correo.com`. Habilita la búsqueda de empresas y los estados financieros | La búsqueda no encuentra empresas y la ficha solo muestra precio, gráfica y riesgo |
| `FRED_API_KEY` | Recomendable, gratis ([pedirla](https://fred.stlouisfed.org/docs/api/api_key.html)) | Tasa libre de riesgo para Sharpe, alfa y el CAPM del DCF, y la macro del dashboard | Se usa 0 % en riesgo y 4 % en valoración, con un aviso en pantalla, y el dashboard queda sin macro |
| `BACKUP_COPY_DIR` | Opcional | Carpeta de Windows (ruta de WSL, ej. `/mnt/c/Users/<usuario>/Documents/S15-DATA`) donde se copia el respaldo semanal | Los respaldos quedan solo dentro de Docker |
| `FINNHUB_API_KEY` | Recomendable, gratis ([pedirla](https://finnhub.io/register)) | Industria de cada empresa (sector más preciso) y sus pares | El sector sale del código SIC y la pestaña Pares queda vacía |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Opcional | Recibir las alertas en el celular (pasos en [Alertas](#alertas)) | Los avisos quedan solo en la vista Alertas |
| `NEWS_SENTIMENT` | Ya viene en `true` | Califica el tono de cada titular con un modelo de lenguaje local (83 MB, se descarga solo la primera vez) | Con `false`, las noticias se muestran sin calificar |
| `ALPACA_*`, `TIINGO_API_KEY` | Todavía no | Respaldo de precios si yfinance falla | Nada cambia por ahora |

`JOBS_TIMEZONE` y `LOG_LEVEL` ya traen el valor correcto. `.env` no se sube a git.

### 3. Arrancar

```bash
make up          # equivale a: docker compose up -d --build
make ps          # db, api y worker deben quedar "running" (api y db "healthy")
```

La primera vez tarda unos minutos porque construye la imagen (compila el frontend e instala las dependencias de Python). Después abre:

- **La app:** <http://localhost:8000>
- **La documentación de la API:** <http://localhost:8000/api/docs>

### 4. Primeros pasos

1. **Busca una empresa** en la barra superior, por ticker o por nombre (ej. `NVDA` o `Microsoft`). La primera consulta de un ticker descarga sus precios y sus filings de la SEC y tarda entre 3 y 10 s. Después sale de la base en menos de 1 s.
2. **Recorre las pestañas** de la ficha: Resumen, Gráfica, Financieros, Ratios, Valoración y Riesgo. Cada métrica tiene un ícono (?) que lleva a su explicación en el Glosario.
3. **Agrega la empresa a tu lista** con el botón «Agregar a la lista». Lo que esté en la lista se actualiza solo (los precios, cada hora con el mercado abierto; lo demás, cada día) y aparece en el screener de **Lista**.
4. **Revisa Estado de datos** (`/datos`): ahí ves qué proveedores están configurados, cuándo se actualizó cada dato y si algo falló.

### Uso diario

- Docker arranca junto con WSL y levanta los contenedores solo. Si WSL estuvo cerrado a la hora de un job, el worker lo corre al abrirlo, una sola vez aunque se hayan perdido varios horarios.
- `make down` detiene todo; los datos se conservan. `make logs` muestra los logs de `api` y `worker`.
- **Actualizar la app:** `make backup && git pull && make up`. Las migraciones de la base se aplican solas al arrancar.

### Si algo no funciona

| Síntoma | Qué revisar |
|---------|-------------|
| `api` no queda `healthy` | `make logs`: si falta o es inválida una variable, el mensaje dice cuál. Revisa `.env` |
| La búsqueda no encuentra nada o la SEC responde 403 | `SEC_USER_AGENT` vacío o sin correo |
| El puerto 5432 u 8000 está ocupado | Otro Postgres u otra app usa ese puerto. Detenla o cambia el puerto en `docker-compose.yml` |
| Faltan datos o se ven atrasados | La vista **Estado de datos** indica qué proveedor falló y cuándo |
| El navegador muestra `Invalid host header` | Abriste la app con un nombre distinto de `localhost` o `127.0.0.1`. Ver [Seguridad](#seguridad) |

---

## Qué ofrece

Las capturas muestran NVIDIA (NVDA) al cierre del 30 nov 2026, en tema oscuro. La app también tiene tema claro y un modo automático que sigue al sistema.

### Mercado (inicio)

La página de inicio es un dashboard: índices (S&P 500, Nasdaq 100, Dow Jones, Russell 2000), un mapa de calor de los 11 sectores por periodo, las que más suben y bajan de tu lista con sus próximos reportes y dividendos, y la macro de FRED (tasas, inflación, desempleo, PIB, VIX, spread high yield, dólar) con la curva de rendimientos de hoy contra hace un año. La primera vez descarga lo que falte (unos segundos); después lo actualiza el job de precios.

### Ficha de empresa

Cada ticker tiene su ficha en `/empresa/<ticker>`, con una pestaña por tipo de análisis. Cada pestaña carga sus datos por separado, así que el resumen aparece rápido aunque los financieros tarden.

#### Resumen

La captura de arriba. Responde «¿qué es la empresa y cómo está hoy?»:

- **Encabezado:** precio y cambio del día, exchange e industria (NVDA: $152.55, ▲ +1.4 %, Nasdaq · Semiconductors & Related Devices).
- **Indicadores clave:** market cap ($3.7 T), Enterprise Value, P/E TTM (19.3x), EV/EBITDA (18.5x), dividend yield (0.3 %), beta a 5 años (2.09), volumen promedio y la posición en el rango de 52 semanas ($124.50 a $243.37).
- **Señales técnicas resumidas:** cada indicador se marca como alcista ▲, bajista ▼ o neutral. En el ejemplo: «1 alcistas · 3 bajistas · 3 neutrales», con el precio debajo de su SMA 200 y el MACD como única señal alcista.
- **Datos de la empresa:** industria según su código SIC, CIK, tipo de reporte (10-K o 20-F) y cierre del año fiscal.

#### Gráfica

![Gráfica de velas con SMA 50/200, volumen, RSI y MACD](docs/img/ficha-grafica.png)

Gráfica financiera interactiva (TradingView Lightweight Charts):

- Velas, línea o área, en velas diarias, semanales o mensuales, de 1 mes al historial completo.
- **1D y 1S** (también en Resumen): barras de 15 min de la última sesión o de las últimas 5, en hora de Nueva York y sin ajustar, con los mismos superpuestos y paneles calculados sobre esas barras. Sirven para cualquier ticker: al abrirlos se descargan si la última descarga es anterior al último horario de cotizaciones (cada hora por omisión). Sin eventos (son diarios) ni volumen: el de 15 min de Yahoo no cuadra con el del día (sus barras suman de 0.4 a 2.8 veces el diario), así que el volumen solo se ve de 1M en adelante.
- **Superpuestos:** SMA 20/50/200, EMA 12/26 y bandas de Bollinger (20, 2).
- **Paneles:** volumen, RSI (14), MACD (12, 26, 9), estocástico (14, 3), ADX (14), OBV y ATR (14).
- **Niveles:** soportes y resistencias (zonas donde el precio dio la vuelta varias veces, con sus toques) y retrocesos de Fibonacci del rango visible.
- **Eventos:** marcadores de resultados, dividendos, splits y compras o ventas de insiders, también listados en texto bajo la gráfica.
- En el ejemplo, la SMA 50 cae hacia la SMA 200 tras la baja de noviembre, el volumen se dispara y el RSI está en 39.

Los indicadores se calculan en el backend y se validan contra TA-Lib.

#### Financieros

![Estado de resultados de NVIDIA de FY2017 a FY2026 con CAGR](docs/img/ficha-financieros.png)

Estados financieros sacados directamente de los filings XBRL de la SEC:

- Estado de resultados, balance y flujo de efectivo en vista **anual, trimestral o TTM**.
- Tres modos: valores, **% de cambio anual** y **common-size** (cada partida como % de los ingresos o del activo).
- Barras de ingresos, utilidad neta y flujo libre, y CAGR a 3 y 5 años por partida. En el ejemplo, los ingresos pasan de $6.9 B en FY2017 a $215.9 B en FY2026, con un CAGR a 3 años de 100 %.
- Las partidas que la empresa no reporta y la app calcula (ej. EBITDA = EBIT + D&A) aparecen en cursiva.
- Exportación a CSV.

La normalización resuelve años fiscales no calendario (NVIDIA cierra en enero), el Q4 derivado, los splits y los cambios de tags XBRL. Las cifras de la muestra de validación cuadran exactas con los 10-K ([`docs/validacion-muestra.md`](docs/validacion-muestra.md)).

#### Ratios y scores de calidad

- **Ratios** de valoración, rentabilidad, crecimiento, liquidez, solvencia, eficiencia y retorno al accionista. Cada uno muestra su valor actual, una sparkline de 10 años y su percentil contra su propia historia. Al hacer clic se abre su serie con la media y una banda de ±1σ.
- **Piotroski F-Score** (0–9) con el checklist de cada criterio y su evolución por año.
- **Z de Altman** (Z original para manufactura, Z″ para el resto) con barra de zonas segura, gris y de peligro.
- **M-Score de Beneish:** señal de posible manipulación de utilidades cuando pasa de −1.78 (NVDA: −1.15, por el crecimiento de sus ventas y activos). Cada uno de sus 8 índices aparece junto a los promedios de las empresas típicas y de las manipuladoras del estudio original, con los que superan a estas últimas resaltados. Es una alerta para revisar los estados, no una prueba.
- Los ratios que no aplican (ej. ROE con capital contable negativo, o scores de bancos) salen como N/A y explican el motivo.

#### Valoración

Calcula un **DCF** con supuestos precargados (cada uno dice de dónde sale y se puede editar) y lo recalcula en vivo al cambiarlos. Incluye:

- Flujos proyectados y la sensibilidad del valor al WACC y al crecimiento terminal.
- **DCF inverso:** el crecimiento implícito en el precio actual.
- **Múltiplos históricos**, **Graham** y **DDM**.
- Un **football field** que resume el rango de valor de cada método frente al precio.

Los supuestos se guardan como escenarios. Con `FRED_API_KEY`, la tasa libre de riesgo sale del Treasury a 10 años; sin ella se usa 4 % de referencia.

Con los pares cargados, **Comparables** calcula el precio si la empresa cotizara a la mediana del P/E, EV/EBITDA y P/FCF de sus pares, y su rango entra al football field.

#### Riesgo

![Rendimientos por periodo, base 100 vs SPY, drawdown, histograma con VaR y volatilidad móvil](docs/img/ficha-riesgo.png)

Responde «¿cuánto ha rendido y con cuánto riesgo?»:

- **Rendimientos por periodo** (1 día a 10 años) de la acción, en precio y total con dividendos, frente al S&P 500 (SPY). En el ejemplo: NVDA +226.2 % a 3 años contra +66.5 % del SPY, pero −13.8 % en el último año contra +8.4 %.
- **Rendimiento acumulado en base 100** contra SPY y **drawdown** desde máximos (NVDA llegó a −65 % en 2022).
- **Distribución de rendimientos diarios** con el VaR 95 % marcado (−4.3 % en un día).
- **Volatilidad móvil** de 63 y 252 días, Sharpe y beta móviles, y mapa de calor de rendimientos mensuales.
- Volatilidad anualizada, Sharpe, Sortino, beta, alfa de Jensen, CVaR, máximo drawdown y correlación con SPY.

#### Pares

Responde «¿cómo se compara con su industria?». Los pares son los de Finnhub (misma industria) y se pueden editar.

- **Tabla comparativa** por categoría (valoración, rentabilidad, crecimiento, salud, tamaño y riesgo), con la mediana de los pares. Cada celda se colorea según su posición en el grupo: azul el mejor, rojo el peor.
- **Posición frente a sus pares:** puntaje 0–100 por categoría.
- **Dispersión** de dos métricas a elegir (ej. EV/EBITDA contra crecimiento de ingresos), con el tamaño del punto según market cap.
- **Rendimiento en base 100** de la empresa, sus pares y el ETF de su sector.

La primera vez se descargan los datos de cada par (unos segundos cada uno) y la tabla se llena conforme llegan; después salen de la caché.

#### Analistas e insiders

Responde «¿qué esperan los analistas y qué hacen los directivos?»:

- **Precio objetivo** (mínimo, promedio, mediana y máximo contra el precio) y **recomendaciones** por mes.
- **Sorpresas de EPS** de los últimos trimestres y **estimados** del trimestre y año fiscal, con su tendencia de 90 días y las revisiones al alza o a la baja.
- **Próximos eventos:** reporte de resultados (con la hora y el EPS estimado), ex-dividendo y pago. También aparecen en el Resumen.
- **Insiders:** compras y ventas en mercado por mes y la tabla de Formularios 4 con el cargo de cada persona.
- **Institucionales** (principales tenedores 13F), **short interest** y **dividendo por acción** por año.
- **Noticias** de los últimos 30 días con su **sentimiento**: un modelo de lenguaje que corre en tu computadora califica cada titular como positivo ▲, neutral ● o negativo ▼. Arriba, el puntaje de 7 y 30 días (de −1 a 1) y los titulares por día según su tono. Solo cuentan los que mencionan a la empresa: Finnhub mezcla notas de otras (en NVDA, 475 de 1,113 la mencionan), que se marcan y se pueden ocultar.

Las fuentes son Finnhub y Yahoo Finance; los ETF no tienen esta pestaña.

### Comparador

En **Comparar** (`/comparar?t=AAPL,MSFT`) pones hasta 5 tickers lado a lado: las mismas métricas de la ficha, el puntaje por categoría, la dispersión y el rendimiento en base 100. Desde la pestaña Pares, «Abrir en el comparador» lleva la empresa y sus primeros pares.

### Lista de interés y screener

En **Lista** (`/lista`) agregas los tickers que sigues, con notas y etiquetas. En la ficha, el botón «Agregar a la lista» hace lo mismo.

**Precios durante la sesión.** Con el mercado abierto, la lista toma el precio del momento cada hora (10:00, 11:00 … 15:00 y una última a las 16:05, hora de Nueva York). El selector «Precios con el mercado abierto» lo cambia a cada 15 o 30 min, cada 2 horas o solo al cierre, y dice cuándo llega la siguiente. Con ese precio se recalculan el cambio del día, los rendimientos, el técnico, el riesgo y los múltiplos (P/E, market cap, yield…), y el encabezado dice de qué hora son. Es provisional: la ficha, el backtesting y las alertas siguen con cierres, y cuando llega el cierre oficial la lista vuelve a él.

**Vistas Día y Semana.** Junto a Tabla y Mapa, la lista tiene una gráfica por ticker con su precio cada 15 minutos en la última sesión (Día) o en las últimas 5 (Semana), contra el cierre anterior. Las barras llegan en la misma consulta que la cotización, así que la línea crece con cada actualización y un punto marca la última. Respetan los filtros y el orden del screener.

El **screener** de la misma vista filtra la lista por cualquier métrica, señal, sector, zona de Altman o etiqueta. Trae presets (Value, Quality, Growth, Dividendos, Magic Formula, Momentum), filtros guardados, columnas a elegir, exportación a CSV y un mapa por sector (tamaño = market cap, color = rendimiento del periodo).

Los ETF y fondos (VOO, IAU, SLV…) se reconocen con el tipo que reporta el proveedor de precios. Muestran precio, técnico y riesgo, pero no estados financieros, scores ni valoración, aunque presenten 10-K como los fideicomisos de oro o plata.

### Portafolio

En **Portafolio** (`/portafolio`) registras tus operaciones y la app calcula lo demás, en dólares:

- **Posiciones:** valor, costo promedio, ganancia realizada y no realizada, dividendos, rendimiento ponderado por tiempo (TWR) y por dinero (TIR).
- **Análisis:** rendimiento contra SPY, valor contra lo aportado, asignación por sector y posición, riesgo del último año (el de tu historial y el de lo que tienes hoy) y correlación entre posiciones.
- **Dividendos:** lo recibido por mes o año, lo proyectado a 12 meses y las próximas fechas ex. Se calculan solos; si recibiste otro monto, por ejemplo después de impuestos, lo corriges ahí.
- **Transacciones:** compras, ventas, depósitos y retiros, a mano o importando un CSV.

Captura la cantidad y el precio del día de la operación: los splits posteriores se ajustan solos. Los depósitos son opcionales; si una compra supera el efectivo registrado, la diferencia cuenta como aportación. El costo es promedio, no por lotes, así que no sustituye tu cálculo fiscal.

El CSV usa estas columnas (la app descarga una plantilla y exporta en el mismo formato):

```csv
fecha,tipo,ticker,cantidad,precio,comision,monto,notas
2025-01-06,deposito,,,,,5000,
2025-01-07,compra,AAPL,10,242.21,1.50,,
2025-03-03,venta,AAPL,4,238.03,1.50,,
```

Antes de guardar muestra qué es nuevo, qué ya estaba y qué tiene errores. Si hay errores no guarda nada, y repetir un archivo no duplica operaciones.

### Alertas

En **Alertas** (`/alertas`) defines reglas y recibes un aviso cuando se cumplen. Desde la ficha, «Crear alerta» abre el formulario con el ticker puesto.

| Alerta | Avisa cuando… |
|--------|---------------|
| Precio | El cierre cruza un nivel, hacia arriba o hacia abajo. Si después hay un split, el nivel se ajusta solo |
| Medias | La SMA 50 cruza la SMA 200: cruce dorado (hacia arriba) o de la muerte (hacia abajo) |
| RSI | El RSI 14 cruza un umbral, ej. arriba de 70 (sobrecompra) o abajo de 30 (sobreventa) |
| Score | Cambia el F-Score de Piotroski o la zona Z de Altman (segura, gris o peligro) |
| Resultados | La próxima fecha de reporte cae dentro de los próximos días (7 por omisión). Si la empresa la cambia, avisa de nuevo |

Cada regla revisa un ticker o un grupo: la lista de interés, el portafolio o ambos. Las de grupo siguen solas los tickers que entran y salen. Las de precio son de un solo ticker, y las de score y resultados no aplican a ETFs.

Cómo funcionan:

- **Con el cierre del día.** Se revisan al terminar los jobs de precios, filings y analistas, con WSL abierto; no hay alertas intradía (las cotizaciones de la lista no las revisan).
- **Solo al empezar a cumplirse.** Un RSI que sigue abajo de 30 no vuelve a avisar cada día: avisa de nuevo cuando sale y vuelve a entrar. Al crear una regla, lo que ya se cumple ese día no genera aviso.
- **Sin perder días.** Si WSL estuvo cerrado, al abrirlo revisa cada sesión que faltó y manda un solo mensaje con todo.
- Pausar o cambiar una regla la hace empezar de cero. Borrarla conserva sus avisos.

Los avisos quedan en la bandeja de la vista, con un contador de no leídos en el menú. Para recibirlos también en **Telegram**:

1. En Telegram, abre un chat con **@BotFather**, manda `/newbot` y sigue los pasos. Al final te da el token del bot.
2. Abre un chat con tu bot nuevo y mándale cualquier mensaje.
3. Abre en el navegador `https://api.telegram.org/bot<token>/getUpdates` (con tu token). En la respuesta, el número en `"chat":{"id": ...}` es tu chat id.
4. Pon los dos valores en `.env` (`TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID`) y reinicia con `make up`.
5. En Alertas, «Mandar mensaje de prueba» confirma que llega.

Llega un mensaje por revisión con todos los avisos nuevos. Si Telegram falla, el job queda como parcial en Estado de datos y los avisos pendientes se reintentan en las siguientes revisiones durante 3 días. El token nunca se escribe en los logs.

### Backtesting

En **Backtesting** (`/backtesting`) pruebas cómo le habría ido a una regla con los datos guardados, contra SPY:

- **Cruce de medias:** en un ticker, invertido mientras la SMA rápida (50 por omisión) está arriba de la lenta (200) y en efectivo cuando queda abajo. Se compara también contra comprar y mantener el ticker.
- **Screener:** los filtros y el orden de un preset o de un filtro guardado de la Lista, sobre tu lista de interés o hasta 40 tickers que escribas. Rebalancea cada mes, trimestre o año en partes iguales, con todos los que pasan o solo los N primeros. Se compara también contra el universo completo en partes iguales.

Muestra CAGR, volatilidad, Sharpe y máximo drawdown de cada línea, la curva de capital (lineal o logarítmica), el drawdown, las operaciones con su rendimiento y, en el screener, quién entró en cada rebalanceo.

Cómo simula:

- La señal sale con el cierre y se opera en la **apertura siguiente**. Precios ajustados (dividendos reinvertidos), acciones fraccionarias, sin apalancamiento ni ventas en corto. El efectivo rinde la tasa del T-bill a 3 meses.
- **Costo por operación** de 0.1 % del monto operado por omisión (comisión y deslizamiento).
- **Fundamentales point-in-time:** en cada fecha usa los del último 10-K o 10-Q presentado antes de ese día, con sus cifras originales aunque después se hayan corregido. Se calculan con las respuestas de la SEC ya guardadas: el job `filings` los mantiene al día para la lista, y la primera vez que pruebas un ticker fuera de ella tarda unos segundos más.
- El resultado avisa sus sesgos: solo hay empresas que cotizan hoy (sesgo de supervivencia), tu lista se eligió sabiendo a quién le fue bien, y el sector y las etiquetas son los de hoy.

Los backtests no se guardan: cada corrida usa los datos de ese momento.

### Actualización automática

Los tickers de la lista, las posiciones abiertas del portafolio y los tickers con alguna alerta activa se actualizan solos (horarios de Nueva York):

| Job | Cuándo | Qué hace |
|-----|--------|----------|
| `filings` | Diario, 07:00 | Revisa en la SEC si hay 10-K/10-Q nuevos; solo con filing nuevo descarga `companyfacts`. Calcula los fundamentales point-in-time que falten para el backtesting |
| `precios_macro` | Días hábiles de NYSE, 18:30 | Precios de la lista y el portafolio, de los índices y de los 11 ETFs sectoriales, las 17 series de FRED del dashboard y snapshot de la lista |
| `analistas_eventos` | Diario, 06:00 | Analistas, calendario, insiders, noticias, precio objetivo, estimados y short interest; industria, pares e institucionales cada 7 días |
| `cotizaciones` | Cada hora con el mercado abierto (elegible en la lista) | Precio del momento de la lista de interés, su snapshot a ese precio y sus barras de 15 min de las últimas 5 sesiones (vistas Día y Semana). Si el cierre ya se publicó, trae el cierre y completa las barras del día |
| `mantenimiento` | Domingos, 03:00 | Borra datos vencidos (respuestas crudas, bitácora de llamadas, snapshots de más de un año, cotizaciones de más de 7 días, barras de 15 min de más de 14) y genera el respaldo semanal |

Al terminar `filings`, `precios_macro` y `analistas_eventos` se revisan las alertas (las cotizaciones no las disparan).

«Actualizar ahora», en la lista, deja una solicitud que el worker toma en menos de un minuto. El historial de ejecuciones queda en la tabla `job_runs`.

### Glosario y Estado de datos

- **Glosario** (`/glosario`): qué mide cada dato y cómo se calcula, con búsqueda. Cada métrica de la ficha enlaza a su entrada.
- **Estado de datos** (`/datos`): proveedores configurados, uso de cuota de cada API, última actualización por ticker y problemas de calidad detectados.

---

## Desarrollo

Requiere, además de Docker, [uv](https://docs.astral.sh/uv/) (Python 3.13) y pnpm 10 (Node 22).

```bash
make api-dev        # API con recarga automática (base s15_dev)
make frontend-dev   # Vite en http://localhost:5173, con /api redirigido a :8000
make worker-dev     # worker desde la terminal
make help           # resto de comandos
```

Bases de datos en el mismo servidor de Postgres: `s15` (uso diario), `s15_dev` (desarrollo) y `s15_test` (pruebas).

### Pruebas y calidad

```bash
cd backend && uv run pytest --cov && uv run ruff check . && uv run mypy   # requiere `make db`
cd frontend && pnpm test && pnpm lint && pnpm typecheck
cd frontend && pnpm gen:api    # regenera los tipos del frontend tras cambiar la API
```

En las pruebas nunca se llama a APIs reales.

### Configuración de proveedores

Las variables de cada proveedor están en la tabla del [inicio rápido](#2-descargar-y-configurar). La prioridad de proveedores por tipo de dato está en `backend/config/providers.yaml`: si uno falla, se intenta el siguiente.

### Fundamentales

- **Mapa de conceptos:** `backend/src/app/normalization/concepts.yaml` (tags XBRL → conceptos).
- **CIKs anteriores:** `predecessors.yaml`, para empresas que cambiaron de CIK.
- **Reprocesar:** cada empresa guarda la versión de la normalización con la que se calculó (una huella de los dos YAML y de `NORMALIZATION_CODE_VERSION` en `services/fundamentals.py`). Si cambia, se vuelve a normalizar sola con las respuestas guardadas la próxima vez que se abre su ficha o se arma su snapshot, sin llamar a la SEC. Al cambiar el cálculo en Python hay que subir `NORMALIZATION_CODE_VERSION`. `make renormalize` (o `make renormalize TICKERS="XOM MCD"`) sigue disponible para forzarlo.
- **Point-in-time (backtesting):** la tabla `fundamentals_pit` guarda, por empresa y fecha de filing, lo que se conocía ese día (normalizando solo los hechos presentados hasta entonces). Cada estado lleva la versión de la normalización, `PIT_CODE_VERSION` (en `services/pit.py`) y los splits; si alguna cambia, se recalcula solo en el siguiente job `filings` o backtest.
- **Validación:** la tabla contra los 10-K está en [`docs/validacion-muestra.md`](docs/validacion-muestra.md). Los fixtures de regresión se regeneran con `backend/scripts/build_sec_fixtures.py`.

### Sentimiento de noticias

- **Modelo:** DistilRoBERTa ajustado con noticias financieras, en ONNX (83 MB). La API o el worker lo descargan de Hugging Face la primera vez que hay titulares que calificar, a `MODELS_DIR` (por omisión `~/.cache/s15/models`; en Docker, el volumen `models`), y verifican su SHA-256. La telemetría de onnxruntime está apagada.
- **Otros nombres de una empresa:** si los titulares la mencionan con un nombre que no sale de su razón social (Google por Alphabet), agrégalo en `backend/config/news_aliases.yaml`. Se lee en cada consulta.
- **Cambiar de modelo o de método:** cada titular guarda con qué modelo y versión se calificó (`MODEL` y `SCORING_VERSION` en `services/sentiment.py`); al cambiarlos, lo guardado se vuelve a calificar solo.

### Glosario

El texto del glosario está en `backend/src/app/api/glossary.yaml` y las partidas toman sus tags XBRL de `concepts.yaml`. Al agregar un ratio, partida, KPI o indicador, la prueba `tests/api/test_glossary.py` falla hasta que tenga su entrada.

## Estructura

```
backend/    FastAPI + SQLAlchemy + Alembic + worker de jobs (paquete `app`)
frontend/   React + TypeScript + Vite
docker/     scripts de inicialización de la base
docs/       validación contra los 10-K y capturas del README
```

## Seguridad

S15 es una app personal: no tiene usuarios ni contraseñas, así que quien llegue al puerto 8000 puede ver y modificar tu lista de interés y tu portafolio, y lanzar actualizaciones. Por eso Docker Compose publica los puertos solo en `127.0.0.1`. **No la expongas a internet ni a tu red** (cambiar los puertos a `0.0.0.0`, un túnel o un proxy público) sin agregarle antes autenticación.

- La API solo responde a `localhost` y `127.0.0.1`. Para abrirla con otro nombre, agrégalo a `ALLOWED_HOSTS` en `.env` (separados por coma).
- Rechaza las peticiones que modifican datos enviadas desde otra página abierta en tu navegador.
- Las API keys y la contraseña de la base van en `.env`, que no se sube a git.

Para reportar una vulnerabilidad, usa **Report a vulnerability** en la pestaña **Security** del repositorio en lugar de abrir un issue público.

## Respaldos

El job `mantenimiento` respalda la base de uso diario cada domingo a las 03:00 con `pg_dump`. Guarda el archivo en el volumen `backups` del worker y una copia en la carpeta de Windows de `BACKUP_COPY_DIR`. En cada lugar se conservan los últimos 8. Si el respaldo o la copia fallan, el job queda como parcial y lo dice en Estado de datos.

```bash
make backup                                   # respaldo manual en backups/s15-AAAAMMDD-HHMMSS.dump
make restore FILE=backups/s15-....dump        # restaura sobre la base de uso diario
make restore FILE=/mnt/c/Users/<usuario>/Documents/S15-DATA/s15-....dump   # desde la copia de Windows
docker compose exec worker ls -l /backups     # respaldos automáticos dentro del volumen
```

## Llevarla a un VPS

Para que los jobs y las alertas corran sin abrir WSL y abrir la app desde el celular, [`docs/vps.md`](docs/vps.md) explica cómo moverla a un servidor de ~US$5–10 al mes con 2 GB de RAM, entrando solo por Tailscale (sin exponerla a internet) y llevando los datos con un respaldo.
