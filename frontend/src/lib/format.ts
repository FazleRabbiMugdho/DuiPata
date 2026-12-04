const nf = new Intl.NumberFormat("en-US")

/** 0.142 -> "14.20%" (two decimals, always). */
export function pct(fraction: number, dp = 2): string {
  return `${(fraction * 100).toFixed(dp)}%`
}

/** 142 -> "142.0×" */
export function burn(x: number): string {
  return `${x.toFixed(1)}×`
}

/** 4260 -> "4,260" */
export function count(n: number): string {
  return nf.format(n)
}

/** 22 -> "22 min ago" */
export function minAgo(minutes: number): string {
  if (minutes < 1) return "just now"
  if (minutes < 120) return `${minutes} min ago`
  return `${Math.round(minutes / 60)} h ago`
}
