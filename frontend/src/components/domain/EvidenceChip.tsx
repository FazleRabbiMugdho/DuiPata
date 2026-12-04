"use client"

import Link from "next/link"
import { useState } from "react"
import { KitIcon } from "./KitIcon"
import { EvidenceLabel, type EvidenceKind } from "./EvidenceLabel"
import type { IconName } from "@/lib/icon-names"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { cn } from "@/lib/utils"

export type EvidenceSourceKind = "metric" | "log" | "span" | "commit" | "request" | "counter" | "change"
const ICON: Record<EvidenceSourceKind, IconName> = {
  metric: "dp-metric", log: "dp-log", span: "dp-span", commit: "dp-commit", request: "dp-query", counter: "dp-counter-reset", change: "dp-commit",
}

const PORT: Partial<Record<EvidenceSourceKind, string>> = { metric: "metrics", counter: "metrics", log: "logs", span: "traces" }

export type EvidenceRefView = {
  id: string
  kind: EvidenceSourceKind
  /** The exact query that produced the record: copy it and get the same rows. */
  query: string
  label?: EvidenceKind
  record?: unknown
}

/** M23: light the row that carries this evidence id, scroll to it, fade after 600 ms. Rows opt in with data-evidence-id. */
export function flashEvidence(id: string): boolean {
  const row = document.querySelector<HTMLElement>(`[data-evidence-id="${CSS.escape(id)}"]`)
  if (!row) return false
  row.scrollIntoView({ block: "center", behavior: "smooth" })
  row.classList.remove("m23-flash")
  void row.offsetWidth // restart the animation
  row.classList.add("m23-flash")
  window.setTimeout(() => row.classList.remove("m23-flash"), 700)
  return true
}

/** Every claim links to its evidence. Click: the source row flashes, and the exact record and query open in a sheet. */
export function EvidenceChip({ evidence, className }: { evidence: EvidenceRefView; className?: string }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button
        type="button"
        onClick={() => {
          flashEvidence(evidence.id)
          setOpen(true)
        }}
        className={cn(
          "relative inline-flex items-center gap-1.5 rounded-sm border border-line-strong bg-surface-2 px-2 py-0.5 font-mono text-xs text-ink transition-colors hover:border-brand hover:text-brand after:absolute after:-inset-2.5 after:content-['']",
          className,
        )}
        aria-label={`Evidence ${evidence.id}, ${evidence.kind}. Open the record and its query.`}
      >
        <KitIcon name={ICON[evidence.kind]} size={16} />
        {evidence.id}
      </button>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent className="w-full max-w-lg overflow-y-auto sm:max-w-lg">
          <SheetHeader>
            <SheetTitle className="flex flex-wrap items-center gap-2 font-mono">
              <KitIcon name={ICON[evidence.kind]} size={20} />
              {evidence.id}
              {evidence.label ? <EvidenceLabel kind={evidence.label} /> : null}
            </SheetTitle>
            <SheetDescription>Exact query. Run it and you get the same rows.</SheetDescription>
          </SheetHeader>
          <div className="space-y-4 px-4 pb-6">
            <pre className="overflow-x-auto rounded-md border border-line bg-inset p-3 text-xs whitespace-pre-wrap break-all">{evidence.query}</pre>
            {PORT[evidence.kind] ? (
              <Link href={`/telemetry?port=${PORT[evidence.kind]}&q=${encodeURIComponent(evidence.query)}&flash=${encodeURIComponent(evidence.id)}`} className="inline-flex min-h-11 items-center rounded-md border border-line-strong px-4 text-sm font-medium no-underline hover:border-brand">
                Open in the telemetry explorer
              </Link>
            ) : null}
            {evidence.record !== undefined ? (
              <pre className="max-h-96 overflow-auto rounded-md border border-line bg-inset p-3 text-xs">{JSON.stringify(evidence.record, null, 2)}</pre>
            ) : null}
          </div>
        </SheetContent>
      </Sheet>
    </>
  )
}
