"use client"

import { KitIcon } from "./KitIcon"
import { SourceBanner } from "@/features/observability/SourceBanner"
import { useStore } from "@/store"
import { cn } from "@/lib/utils"

export type DegradedVariant = "read-only" | "ai-unavailable" | "source-degraded"

const COPY: Record<DegradedVariant, { title: string; body: string }> = {
  "read-only": { title: "Read-only mode", body: "The audit store is unreachable, so DuiPata fails closed. History stays readable. Nothing can change." },
  "ai-unavailable": { title: "AI unavailable", body: "Your input is kept. The rules fallback is analysing; review the evidence by hand until the model returns." },
  "source-degraded": { title: "A telemetry source is degraded", body: "Numbers show only what could still be read. Gaps are named on each card." },
}

/** M28: slides in once, never loops. Role "alert" for read-only, "status" for the softer two. */
export function DegradedBanner({ variant, className, message }: { variant: DegradedVariant; className?: string; message?: string }) {
  const c = COPY[variant]
  return (
    <div
      role={variant === "read-only" ? "alert" : "status"}
      data-variant={variant}
      className={cn("m28-banner flex items-start gap-3 border-b border-sev-2 bg-sev-2-bg px-4 py-3 text-sev-2", className)}
    >
      <KitIcon name="dp-degraded" size={20} className="mt-0.5" />
      <p className="text-sm text-ink">
        <strong className="font-semibold text-sev-2">{c.title}.</strong> {message ?? c.body}
      </p>
    </div>
  )
}

/** The shell's slot: shows whichever degraded state Track 4 set in the store. */
export function DegradedSlot() {
  const degraded = useStore((s) => s.degraded)
  return degraded ? <DegradedBanner variant={degraded} /> : <SourceBanner />
}
