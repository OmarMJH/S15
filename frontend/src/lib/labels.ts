/** Nombres en español de los datasets de `data_freshness`. */
const DATASET_LABELS: Record<string, string> = {
  prices: 'Precios',
  quotes: 'Cotizaciones intradía',
  fundamentals: 'Fundamentales',
  ticker_catalog: 'Catálogo de tickers',
  'macro:DTB3': 'Tasa libre de riesgo (DTB3)',
  'macro:DGS10': 'Treasury a 10 años (DGS10)',
}

export function datasetLabel(dataset: string): string {
  return DATASET_LABELS[dataset] ?? dataset
}
