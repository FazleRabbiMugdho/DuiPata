import type { ReactNode } from "react"
import { cn } from "@/lib/utils"

export type EvidenceKind = "implemented" | "simulated" | "measured" | "proposed"
const TEXT: Record<EvidenceKind, string> = {
  implemented: "implemented",
  simulated: "simulated",
  measured: "measured",
  proposed: "proposed",
}
const MEANING: Record<EvidenceKind, string> = {
  implemented: "Real code ran and changed real state.",
  simulated: "Run against a simulated cluster; nothing real changed.",
  measured: "Computed from stored telemetry.",
  proposed: "A suggestion nobody has acted on yet.",
}

/** The 14D rule of evidence: every number or chart says whether it was implemented, simulated, measured or proposed. */
export function EvidenceLabel({ kind, className }: { kind: EvidenceKind; className?: string }) {
  return (
    <span
      title={MEANING[kind]}
      data-evidence-label={kind}
      className={cn("inline-flex items-center rounded-sm border px-1.5 py-px font-mono text-[11px] font-medium tracking-wider uppercase", className)}
      style={{ color: `var(--ev-${kind})`, background: `var(--ev-${kind}-bg)`, borderColor: `color-mix(in oklab, var(--ev-${kind}) 40%, transparent)` }}
    >
      {TEXT[kind]}
    </span>
  )
}

/** A container that shows its evidence label. A simulated one sits on the A11 dashed pattern. */
export function EvidenceBox({ kind, children, className }: { kind: EvidenceKind; children: ReactNode; className?: string }) {
  return (
    <div className={cn("relative rounded-md border border-dashed p-4", kind === "simulated" && "pattern-A11", className)} style={{ borderColor: `color-mix(in oklab, var(--ev-${kind}) 45%, var(--line))` }}>
      <div className="absolute -top-3 right-3"><EvidenceLabel kind={kind} /></div>
      {children}
    </div>
  )
}
