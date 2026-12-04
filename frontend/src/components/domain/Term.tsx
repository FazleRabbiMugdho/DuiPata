"use client"

import type { ReactNode } from "react"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { TERMS, type TermId } from "@/lib/terms"

/** A domain term stays exact (SLI, burn rate, DestinationRule) and carries a one-line plain meaning on hover or focus. */
export function Term({ id, children }: { id: TermId; children?: ReactNode }) {
  const t = TERMS[id]
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          className="relative cursor-help border-b border-dotted border-muted-2 font-[inherit] text-inherit after:absolute after:-inset-x-1 after:-inset-y-3 after:content-['']"
          style={{ minHeight: 0 }}
        >
          {children ?? t.term}
        </button>
      </TooltipTrigger>
      <TooltipContent className="max-w-72">
        <p className="font-semibold">{t.term}</p>
        <p className="mt-0.5 text-sm">{t.meaning}</p>
      </TooltipContent>
    </Tooltip>
  )
}
