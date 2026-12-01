const ENTITIES: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}

/**
 * Escapa texto para insertarlo en HTML. Los tooltips de ECharts con `formatter` se pintan como
 * HTML: todo dato que venga de la API (nombres, sectores) pasa por aquí.
 */
export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (ch) => ENTITIES[ch] ?? ch)
}
