"use client"

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

export type Severity = "SEV-1" | "SEV-2" | "SEV-3" | "UNATTRIBUTED"
const TOKEN: Record<Severity, string> = { "SEV-1": "sev-1", "SEV-2": "sev-2", "SEV-3": "sev-3", UNATTRIBUTED: "sev-un" }

/** Severity always carries its reason: hover or focus shows why, and the threshold that decided it. */
export function SeverityBadge({ level, reason, threshold, className }: { level: Severity; reason: string; threshold?: string | null; className?: string }) {
  const t = TOKEN[level]
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          className={cn("relative inline-flex items-center rounded-sm border px-2 py-0.5 font-mono text-xs font-semibold tracking-wide after:absolute after:-inset-2.5 after:content-['']", className)}
          style={{ color: `var(--${t})`, background: `var(--${t}-bg)`, borderColor: `color-mix(in oklab, var(--${t}) 45%, transparent)` }}
          aria-label={`Severity ${level}. ${reason}`}
        >
          {level === "UNATTRIBUTED" ? "UNATTRIBUTED" : level}
        </button>
      </TooltipTrigger>
      <TooltipContent side="bottom" className="max-w-72">
        <p className="font-medium">{reason}</p>
        {threshold ? <p className="mt-1 font-mono text-xs opacity-80">threshold: {threshold}</p> : null}
      </TooltipContent>
    </Tooltip>
  )
}
