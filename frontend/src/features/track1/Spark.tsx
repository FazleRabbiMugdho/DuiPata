import type { SparkData } from "./hooks"

type Props = { data: SparkData; title: string; factor?: number; className?: string }

/**
 * Rolling burn over 72 h as a plain SVG on tokens. A scrape gap is a HATCHED band labelled "no data", never a zero;
 * a counter reset is a dashed marker, never a dip to zero. The amber line is the page factor.
 */
export function Spark({ data, title, factor, className }: Props) {
  const W = 720, H = 132, PAD = 8
  const vals = data.points.map((p) => p[1]).filter((v): v is number => v != null)
  const max = Math.max(...vals, factor ?? 0, 1) * 1.1
  const x = (i: number) => PAD + (i / Math.max(data.n - 1, 1)) * (W - 2 * PAD)
  const y = (v: number) => H - PAD - (v / max) * (H - 2 * PAD)
  const segs: string[] = []
  let cur: string[] = []
  for (const [i, v] of data.points) {
    if (v == null) {
      if (cur.length) segs.push(cur.join(" "))
      cur = []
    } else cur.push(`${x(i).toFixed(1)},${y(v).toFixed(1)}`)
  }
  if (cur.length) segs.push(cur.join(" "))
  const id = `hatch-${title.replace(/\W+/g, "")}`
  return (
    <figure className={className}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={title} className="w-full">
        <title>{title}</title>
        <defs>
          <pattern id={id} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="6" stroke="var(--muted-2)" strokeWidth="2" />
          </pattern>
        </defs>
        <rect x={PAD} y={PAD} width={W - 2 * PAD} height={H - 2 * PAD} fill="none" stroke="var(--line)" />
        {data.gaps.map(([a, b], k) => (
          <g key={`g${k}`} data-testid="spark-gap">
            <rect x={x(a) - 3} y={PAD} width={Math.max(x(b) - x(a), 0) + 6} height={H - 2 * PAD} fill={`url(#${id})`} opacity="0.7" />
            <text x={x(a) + 5} y={PAD + 12} fontSize="10" fill="var(--muted)" fontFamily="var(--font-mono)">no data</text>
          </g>
        ))}
        {data.resets.map((r) => (
          <g key={`r${r}`} data-testid="spark-reset">
            <line x1={x(r)} x2={x(r)} y1={PAD} y2={H - PAD} stroke="var(--ev-simulated)" strokeDasharray="3 3" />
            <text x={x(r) + 4} y={H - PAD - 4} fontSize="10" fill="var(--ev-simulated)" fontFamily="var(--font-mono)">counter reset</text>
          </g>
        ))}
        {factor ? <line x1={PAD} x2={W - PAD} y1={y(factor)} y2={y(factor)} stroke="var(--accent)" strokeDasharray="5 4" /> : null}
        {segs.map((pts, k) => <polyline key={k} points={pts} fill="none" stroke="var(--brand)" strokeWidth="2" strokeLinejoin="round" />)}
      </svg>
      <figcaption className="mt-1 flex justify-between font-mono text-[11px] text-muted-2"><span>−72 h</span>{factor ? <span className="text-human">page factor {factor}×</span> : null}<span>now</span></figcaption>
    </figure>
  )
}
