"use client"

import { API_BASE, ApiError, type ErrorBody } from "@/lib/api/client"
import { useStore } from "@/store"
import type { EvidenceRefView, EvidenceSourceKind } from "@/components/domain/EvidenceChip"
import type { components } from "@/lib/api/schema"

type S = components["schemas"]

export type FlagTableRow = {
  reporter: string
  response_flags: string
  status_code: number
  upstream?: string | null
  count: number
}

export type ReusedCorrectionItem = {
  id: string
  pattern_key: string
  mechanism: string
  object_kind: string
  object_name: string
  rationale: string
}

export type AttributionDetailResponse = {
  incident_id: string
  status: string
  decision_source?: string
  court: S["CourtEntry"][]
  attribution: S["Attribution"] | null
  needs_review: {
    what?: string
    missing?: string[]
    candidates?: string[]
  } | null
  flags_table: FlagTableRow[]
  discriminators: string[]
  sources_searched: string[]
  authorship_reading: string | null
  reused_corrections: ReusedCorrectionItem[]
  narrative: string[]
  ai_unavailable: boolean
  preserved_input?: unknown
  manual_review_options?: string[]
  injection_flags?: Record<string, unknown>[]
  sample?: boolean
}

export type AmplificationReading = {
  part1?: {
    factor?: number
    edge_failures?: number
    upstream_attempts?: number
    explanation?: string
  }
  corrected?: {
    factor?: number
    edge_failures?: number
    upstream_attempts?: number
    explanation?: string
  }
  note?: string
}

export type BlastDetailResponse = {
  incident_id: string
  blast_radius: S["BlastRadius"]
  amplification?: AmplificationReading | null
  severity: "SEV-1" | "SEV-2" | "SEV-3" | "UNATTRIBUTED"
  severity_reason: string
  threshold?: string | null
  sample?: boolean
}

export type CorrectionTarget = {
  mechanism?: string
  object_kind?: string
  object_name?: string
  field?: string | null
  [key: string]: unknown
}

export type CorrectionRecord = {
  id: string
  incident_id: string
  kind: string
  pattern_key: string
  before?: CorrectionTarget
  after?: CorrectionTarget
  mechanism?: string
  object_kind?: string
  object_name?: string
  field?: string | null
  rationale: string
  actor?: string
  role?: string
  created_by?: string
  created_at?: string | null
  reused_in?: string[]
}

export type LearningSummaryResponse = {
  report: S["CalibrationReport"]
  numerators_denominators?: Record<string, string>
  oracle_label?: string
  corrections: CorrectionRecord[]
  sample?: boolean
}

export async function fetchTrack2Json<T>(path: string, init?: RequestInit): Promise<T> {
  const { role, actor } = useStore.getState()
  const headers = new Headers(init?.headers)
  headers.set("X-DuiPata-Role", role)
  headers.set("X-DuiPata-Actor", actor)
  if (init?.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json")
  }
  const resp = await fetch(`${API_BASE}${path}`, { ...init, headers })
  if (!resp.ok) {
    let body: Partial<ErrorBody> = {}
    try {
      body = (await resp.json()) as Partial<ErrorBody>
    } catch {
      body = {}
    }
    throw new ApiError(
      resp.status,
      body.error ?? "HTTP_ERROR",
      body.message ?? `${resp.status} ${resp.statusText}`,
      body.detail ?? {},
    )
  }
  return (await resp.json()) as T
}

export async function fetchTrack2Text(path: string): Promise<string> {
  const { role, actor } = useStore.getState()
  const resp = await fetch(`${API_BASE}${path}`, {
    headers: { "X-DuiPata-Role": role, "X-DuiPata-Actor": actor },
  })
  if (!resp.ok) {
    throw new ApiError(resp.status, "HTTP_ERROR", `${resp.status} ${resp.statusText}`, {})
  }
  return await resp.text()
}

export function evidenceKindFromId(id: string): EvidenceSourceKind {
  if (id.startsWith("MET-")) return "metric"
  if (id.startsWith("CTR-")) return "counter"
  if (id.startsWith("LOG-")) return "log"
  if (id.startsWith("SPN-")) return "span"
  if (id.startsWith("CFG-")) return "change"
  return "commit"
}

export function makeEvidenceRef(id: string, contextHint?: string): EvidenceRefView {
  const kind = evidenceKindFromId(id)
  const queryByKind: Record<EvidenceSourceKind, string> = {
    metric: `query_metrics(evidence_id="${id}")`,
    counter: `query_metrics(counter_id="${id}")`,
    log: `query_logs(evidence_id="${id}")`,
    span: `query_traces(evidence_id="${id}")`,
    change: `list_changes(id="${id}")`,
    commit: `git show ${id}`,
    request: `query_requests(id="${id}")`,
  }
  return {
    id,
    kind,
    query: queryByKind[kind],
    label: "measured",
    record: contextHint ? { evidence_id: id, summary: contextHint } : { evidence_id: id },
  }
}

export function splitNarrativeEvidence(line: string): Array<{ type: "text"; value: string } | { type: "id"; value: string }> {
  const regex = /\[([A-Z0-9_-]{3,20})\]/g
  const parts: Array<{ type: "text"; value: string } | { type: "id"; value: string }> = []
  let lastIndex = 0
  let match: RegExpExecArray | null = regex.exec(line)
  while (match !== null) {
    if (match.index > lastIndex) {
      parts.push({ type: "text", value: line.slice(lastIndex, match.index) })
    }
    parts.push({ type: "id", value: match[1] })
    lastIndex = match.index + match[0].length
    match = regex.exec(line)
  }
  if (lastIndex < line.length) {
    parts.push({ type: "text", value: line.slice(lastIndex) })
  }
  return parts
}
