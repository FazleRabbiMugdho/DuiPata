"use client"

import { useMemo, useState } from "react"
import { useParams } from "next/navigation"
import { useQuery } from "@tanstack/react-query"
import {
  BstTime,
  DecisionSourceTag,
  EmptyState,
  EvidenceLabel,
  Ground,
  KitIcon,
  PageHeader,
  Sprite,
  sourceOf,
} from "@/components/domain"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import type { IconName } from "@/lib/icon-names"
import { TRACK3_KEYS, fetchHistory, type HistoryEntry } from "@/store/slices/remediation"

type CategoryFilter = "all" | "approvals" | "actions" | "verification" | "gitops" | "state"

function eventIcon(type: string): IconName {
  if (type.includes("kill_switch")) return "dp-kill"
  if (type.includes("refused")) return "dp-refused"
  if (type.includes("timed_out")) return "dp-approval-timeout"
  if (type.includes("approval")) return "dp-approve"
  if (type === "pr_merged") return "dp-merge"
  if (type.includes("pr_")) return "dp-pull-request"
  if (type.includes("self_heal") || type.includes("controller")) return "dp-self-heal"
  if (type.includes("sync_")) return "dp-interval"
  if (type.includes("saga")) return "dp-saga"
  if (type.includes("autonomy")) return "dp-autonomy"
  return "dp-history"
}

function matchesCategory(type: string, cat: CategoryFilter): boolean {
  if (cat === "all") return true
  if (cat === "approvals") return type.includes("approval") || type.includes("plan")
  if (cat === "actions") return type.includes("action") || type.includes("saga") || type.includes("stage_completed")
  if (cat === "verification") return type.includes("verif") || type.includes("resolved") || type.includes("reopened") || type.includes("closure")
  if (cat === "gitops") return type.includes("pr_") || type.includes("controller") || type.includes("self_heal") || type.includes("sync_")
  if (cat === "state") return type === "state_changed" || type.includes("autonomy") || type.includes("kill_switch")
  return true
}

/**
 * Screen S7 / C15: Decision History & Audit Ledger on the ruled A10 ledger pattern.
 * Works standalone (`/history/[entityId]`) and embedded inside IncidentShell (S3).
 */
export function AuditHistory({
  embedded = false,
  entityId: propEntityId,
}: {
  embedded?: boolean
  entityId?: string
}) {
  const params = useParams<{ entityId?: string; id?: string }>()
  const entityId =
    propEntityId ||
    (typeof params?.entityId === "string"
      ? params.entityId
      : typeof params?.id === "string"
        ? params.id
        : "")

  const [category, setCategory] = useState<CategoryFilter>("all")
  const [sourceFilter, setSourceFilter] = useState<string>("all")
  const [search, setSearch] = useState("")
  const [expandedSeq, setExpandedSeq] = useState<number | null>(null)

  const { data, isLoading, isError } = useQuery({
    queryKey: TRACK3_KEYS.history(entityId),
    queryFn: () => fetchHistory(entityId),
    enabled: Boolean(entityId),
    retry: false,
  })

  const entries: HistoryEntry[] = useMemo(
    () => data ?? [],
    [data]
  )

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return entries.filter((e) => {
      if (!matchesCategory(e.type, category)) return false
      if (sourceFilter !== "all" && sourceOf(e.decision_source) !== sourceFilter) return false
      if (!q) return true
      const hay = `${e.type} ${e.actor} ${e.role} ${e.note ?? ""} ${JSON.stringify(e.payload ?? {})}`.toLowerCase()
      return hay.includes(q)
    })
  }, [entries, category, sourceFilter, search])

  return (
    <div className="space-y-4">
      {!embedded ? <Ground name="ledger" /> : null}

      {!embedded ? (
        <PageHeader
          eyebrow={`S7 · AUDIT HISTORY & DECISION LEDGER · ${entityId}`}
          title="Immutable Event Ledger"
          lead={
            <span className="flex flex-wrap items-center gap-2 text-xs">
              <span>{entries.length} event(s) in chronological order, all timestamps in BST.</span>
              <EvidenceLabel kind="measured" />
            </span>
          }
        />
      ) : null}

      <Card className="dp-wm-corner-leaf">
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <Sprite name="daybook" size={18} play="once" className="text-brand" />
              Audit Ledger ({filtered.length} / {entries.length})
            </CardTitle>
            <EvidenceLabel kind="measured" />
          </div>
          <CardDescription>
            Every decision carries its origin, role, BST timestamp, and optional before/after payload diff.
          </CardDescription>
        </CardHeader>

        <CardContent className="space-y-3">
          <div className="flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter history by category">
              {(["all", "approvals", "actions", "verification", "gitops", "state"] as CategoryFilter[]).map((cat) => (
                <Button
                  key={cat}
                  type="button"
                  size="sm"
                  variant={category === cat ? "default" : "outline"}
                  onClick={() => setCategory(cat)}
                  className="min-h-11 capitalize"
                >
                  {cat}
                </Button>
              ))}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <select
                value={sourceFilter}
                onChange={(e) => setSourceFilter(e.target.value)}
                aria-label="Filter by decision source"
                className="min-h-11 rounded-md border border-line bg-[var(--surface)] px-2.5 text-xs"
              >
                <option value="all">All sources</option>
                <option value="rule_decided">rule_decided</option>
                <option value="human_confirmed">human_confirmed</option>
                <option value="system_refused">system_refused</option>
                <option value="ai_proposed">ai_proposed</option>
              </select>
              <Input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search actor, type, or note..."
                className="min-h-11 w-full text-xs sm:w-56"
                aria-label="Search audit history"
              />
            </div>
          </div>

          {isLoading && !data ? (
            <div className="dp-skel h-32 rounded-lg" role="status" aria-busy aria-label="Loading history" />
          ) : isError ? (
            <EmptyState
              illustration="A6"
              title="Audit history unavailable"
              next="Start the backend API and ensure the entity ID exists to inspect immutable events."
            />
          ) : filtered.length === 0 ? (
            <EmptyState
              illustration="A6"
              title="No matching ledger entries"
              next="Adjust the category, source, or search filter to see recorded events."
            />
          ) : (
            <div className="pattern-A10 divide-y divide-[var(--line)] rounded-lg border border-line bg-[var(--surface)]">
              {filtered.map((entry) => {
                const payload = (entry.payload ?? {}) as Record<string, unknown>
                const hasDiff = payload.before !== undefined || payload.after !== undefined
                const isReplayed = entry.type === "action_replayed" || payload.outcome_status === "replayed"
                const isExpanded = expandedSeq === entry.seq
                const decSrc = sourceOf(entry.decision_source)
                return (
                  <div key={`${entry.seq}-${entry.type}`} className="px-4 py-3 pl-14 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-[11px] text-muted-2 num">#{entry.seq}</span>
                        <KitIcon name={eventIcon(entry.type)} size={16} className="text-brand" />
                        <span className="font-mono font-semibold">{entry.type}</span>
                        {decSrc ? <DecisionSourceTag source={decSrc} /> : null}
                        {isReplayed ? (
                          <Badge variant="outline" className="font-mono text-[10px] voice-m">
                            REPLAYED
                          </Badge>
                        ) : null}
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-muted-2">
                        <span className="font-mono">
                          {entry.actor} ({entry.role})
                        </span>
                        <BstTime iso={entry.ts} />
                      </div>
                    </div>

                    {entry.note ? <p className="mt-1 text-muted-foreground">{entry.note}</p> : null}

                    {hasDiff ? (
                      <div className="mt-1.5 flex flex-wrap items-center gap-2 font-mono text-[11px] text-muted-2">
                        <span>before: {JSON.stringify(payload.before)}</span>
                        <span>→</span>
                        <span>after: {JSON.stringify(payload.after)}</span>
                      </div>
                    ) : null}

                    <div className="mt-1.5">
                      <button
                        type="button"
                        onClick={() => setExpandedSeq(isExpanded ? null : entry.seq)}
                        className="font-mono text-[11px] text-brand underline-offset-2 hover:underline"
                      >
                        {isExpanded ? "Hide payload" : "Inspect payload"}
                      </button>
                      {isExpanded ? (
                        <pre className="mt-2 overflow-x-auto rounded border border-line bg-[var(--surface-2)] p-2.5 font-mono text-[11px]">
                          {JSON.stringify(payload, null, 2)}
                        </pre>
                      ) : null}
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
