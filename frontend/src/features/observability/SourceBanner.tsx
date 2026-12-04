"use client"

import { DegradedBanner } from "@/components/domain/DegradedBanner"
import { bst } from "@/lib/time"
import { useSources, type Source } from "./hooks"

/** R7: when a telemetry source is DEGRADED or DOWN, say which, since when (BST), and that windows are labelled. */
export function describeSources(sources: Source[]): string | null {
  const bad = sources.filter((s) => s.status !== "OK")
  if (!bad.length) return null
  const parts = bad.map((s) => `${s.name} ${s.status.toLowerCase()}${s.since ? ` since ${bst(s.since)}` : ""}`)
  const path = bad.some((s) => s.name === "metrics") ? "the request path" : "the data already stored"
  return `${parts.join(", ")}. Analysis continues on ${path}; affected windows are labelled.`
}

export function SourceBanner() {
  const q = useSources()
  const msg = q.data ? describeSources(q.data) : null
  return msg ? <DegradedBanner variant="source-degraded" message={msg} /> : null
}
