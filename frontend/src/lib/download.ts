// Marca de orden de bytes: Excel abre el CSV en UTF-8 (acentos) solo si la trae.
const BOM = String.fromCharCode(0xfeff)

/** Guarda un CSV desde el navegador. */
export function downloadCsv(text: string, filename: string) {
  const url = URL.createObjectURL(new Blob([BOM + text], { type: 'text/csv;charset=utf-8' }))
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}
