import { KitIcon } from "./KitIcon"
import type { IconName } from "@/lib/icon-names"
import { cn } from "@/lib/utils"

export const STATES = [
  "DETECTED", "ATTRIBUTING", "ATTRIBUTED", "NEEDS_REVIEW", "PLANNING",
  "AWAITING_APPROVAL", "EXECUTING", "VERIFYING", "RESOLVED", "ESCALATED",
] as const
export type IncidentState = (typeof STATES)[number]

const META: Record<IncidentState, { label: string; token: string; icon: IconName }> = {
  DETECTED: { label: "Detected", token: "detected", icon: "dp-detected" },
  ATTRIBUTING: { label: "Attributing", token: "attributing", icon: "dp-attribute" },
  ATTRIBUTED: { label: "Attributed", token: "attributed", icon: "dp-supported" },
  NEEDS_REVIEW: { label: "Needs review", token: "needs-review", icon: "dp-needs-review" },
  PLANNING: { label: "Planning", token: "planning", icon: "dp-decide" },
  AWAITING_APPROVAL: { label: "Awaiting approval", token: "awaiting-approval", icon: "dp-awaiting" },
  EXECUTING: { label: "Executing", token: "executing", icon: "dp-executing" },
  VERIFYING: { label: "Verifying", token: "verifying", icon: "dp-verify" },
  RESOLVED: { label: "Resolved", token: "resolved", icon: "dp-resolved" },
  ESCALATED: { label: "Escalated", token: "escalated", icon: "dp-escalated" },
}

/** Glyph + exact text + token colours. Re-keyed on change so the M17 state-transition plays once. */
export function StateChip({ state, className }: { state: IncidentState; className?: string }) {
  const m = META[state]
  return (
    <span
      key={state}
      data-state={state}
      className={cn("m17-state inline-flex items-center gap-1.5 rounded-sm border px-2 py-0.5 text-xs font-medium whitespace-nowrap", className)}
      style={{ color: `var(--st-${m.token})`, background: `var(--st-${m.token}-bg)`, borderColor: `color-mix(in oklab, var(--st-${m.token}) 40%, transparent)` }}
    >
      <KitIcon name={m.icon} size={16} />
      {m.label}
    </span>
  )
}
