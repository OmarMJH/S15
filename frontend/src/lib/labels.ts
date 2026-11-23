/** Nombres en español de los datasets de `data_freshness`. */
const DATASET_LABELS: Record<string, string> = {
  prices: 'Precios',
  fundamentals: 'Fundamentales',
  ticker_catalog: 'Catálogo de tickers',
  'macro:DTB3': 'Tasa libre de riesgo (DTB3)',
}

export function datasetLabel(dataset: string): string {
  return DATASET_LABELS[dataset] ?? dataset
}
