import type { ReactNode } from "react"
import { Watermark } from "./Watermark"
import { cn } from "@/lib/utils"

/** A1 Quiet Rows over a W2 Garden Rows watermark (under 6%), then what to do next. Empty is a designed state, not an error. */
export function EmptyState({ title, next, children, className, illustration = "A1" }: { title: string; next: string; children?: ReactNode; className?: string; illustration?: string }) {
  return (
    <section className={cn("relative isolate flex flex-col items-center gap-3 overflow-hidden rounded-lg border border-dashed border-line-strong px-6 py-10 text-center", className)} aria-label={title}>
      <Watermark />
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={`/illustrations/${illustration}.svg`} alt="" width={160} height={120} className="h-28 w-auto text-brand" />
      <h2 className="text-lg font-semibold">{title}</h2>
      <p className="max-w-prose text-sm text-muted-foreground">{next}</p>
      {children}
    </section>
  )
}
