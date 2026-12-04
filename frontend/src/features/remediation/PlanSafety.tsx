"use client"

import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react"
import { useParams } from "next/navigation"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  BstTime,
  DecisionSourceTag,
  EmptyState,
  EvidenceLabel,
  Ground,
  KitIcon,
  PageHeader,
  Sprite,
  StateChip,
  TwoVoice,
  type IncidentState,
} from "@/components/domain"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"
import type { IconName } from "@/lib/icon-names"
import { SEEDED_ACTORS, useStore } from "@/store"
import {
  TRACK3_KEYS,
  closeIncident,
  createIncidentPlan,
  executePlanAction,
  fetchAutonomy,
  fetchIncidentDetail,
  normalizeApiError,
  patchIncident,
  reopenIncident,
  resumeIncident,
  submitPlanApproval,
  submitVerification,
  type GuardVerdict,
  type NormalizedApiError,
  type Plan,
  type PlanAction,
} from "@/store/slices/remediation"

function errorIcon(code: string): IconName {
  if (code === "RECENT_HUMAN_CHANGE") return "dp-history"
  if (code === "APPROVAL_REQUIRED") return "dp-approval-timeout"
  if (code === "CONTROLLER_CONFLICT") return "dp-self-heal"
  if (code === "KILL_SWITCH_ACTIVE") return "dp-kill"
  return "dp-refused"
}

function guardSource(verdict: GuardVerdict): "system_refused" | "rule_decided" | "human_confirmed" {
  if (verdict.verdict === "REFUSE") return "system_refused"
  if (verdict.guard === "approval" && verdict.verdict === "PASS" && verdict.details?.approver) {
    return "human_confirmed"
  }
  return "rule_decided"
}

function verdictStyle(verdict: GuardVerdict["verdict"]): { label: string; colorVar: string } {
  if (verdict === "REFUSE") return { label: "REFUSE", colorVar: "var(--danger)" }
  if (verdict === "REQUIRE_APPROVAL") return { label: "REQUIRE_APPROVAL", colorVar: "var(--accent)" }
  if (verdict === "REWRITE") return { label: "REWRITE", colorVar: "var(--brand)" }
  return { label: "PASS", colorVar: "var(--brand)" }
}

/**
 * Screen S6: Plan & Safety Chain (R4, R5, R6, R11, R12, §12).
 * Works both standalone (`/incidents/[id]/plan`) and embedded in S3 (`IncidentShell`).
 */
export function PlanSafety({
  embedded = false,
  incidentId: propIncidentId,
}: {
  embedded?: boolean
  incidentId?: string
}) {
  const params = useParams<{ id?: string }>()
  const incidentId = propIncidentId || (typeof params?.id === "string" ? params.id : "")
  const role = useStore((s) => s.role)
  const queryClient = useQueryClient()

  const [selectedActionId, setSelectedActionId] = useState<string | null>(null)
  const [rationale, setRationale] = useState("")
  const [editingArgs, setEditingArgs] = useState(false)
  const [argsJsonText, setArgsJsonText] = useState("")
  const [customActionsText, setCustomActionsText] = useState("")
  const [sevEditReason, setSevEditReason] = useState("")
  const [idempotencyKey, setIdempotencyKey] = useState(`exec-${incidentId}-001`)
  const [verifyRationale, setVerifyRationale] = useState("")
  const [lifecycleReason, setLifecycleReason] = useState("")
  const [apiError, setApiError] = useState<NormalizedApiError | null>(null)
  const errorRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (apiError) errorRef.current?.scrollIntoView({ block: "center", behavior: "smooth" })
  }, [apiError])
  const [lastOutcomeMsg, setLastOutcomeMsg] = useState<string | null>(null)

  const { data: autonomy } = useQuery({
    queryKey: TRACK3_KEYS.autonomy,
    queryFn: fetchAutonomy,
    retry: false,
    staleTime: 10_000,
  })

  const { data: detail, isLoading: detailLoading, isError: detailUnavailable } = useQuery({
    queryKey: TRACK3_KEYS.incident(incidentId),
    queryFn: () => fetchIncidentDetail(incidentId),
    enabled: Boolean(incidentId),
    retry: false,
  })

  const incident = detail?.incident
  const plan: Plan | null = detail?.plan ?? null
  const actions = useMemo(() => plan?.actions ?? [], [plan])
  const selectedAction: PlanAction | null = useMemo(
    () =>
      actions.find((a) => a.id === selectedActionId) ??
      actions.find((a) => a.requires_approval) ??
      actions[0] ??
      null,
    [actions, selectedActionId]
  )

  const killSwitchOn = Boolean(autonomy?.kill_switch)
  const effectiveAutonomy = killSwitchOn
    ? "L0"
    : ((autonomy?.per_incident?.[incidentId] ?? autonomy?.default ?? incident?.autonomy_level ?? "L1") as string)

  // Check if any action has a GitOps self-heal conflict or rewrite (C12 card) or sync window/interval note
  const gitopsConflict = useMemo(() => {
    for (const act of actions) {
      for (const v of act.guard_verdicts ?? []) {
        if (
          (v.guard === "self_heal_ownership" && (v.verdict === "REFUSE" || v.verdict === "REWRITE")) ||
          (v.guard === "sync_window" &&
            (v.details?.sync_window_active || v.details?.interval))
        ) {
          return { action: act, verdict: v }
        }
      }
    }
    return null
  }, [actions])

  // Derive Saga progress, PR card, controller events, and R12 Verification from incident history stream
  const { sagaEvents, prRecord, controllerEvents, latestVerification } = useMemo(() => {
    const hist = detail?.history ?? []
    const sEvents = hist.filter((h) => h.type === "saga_step_completed" || h.type === "saga_compensated")
    const prs = hist.filter((h) => h.type === "pr_opened" || h.type === "pr_merged")
    const ctl = hist.filter((h) => h.type === "self_heal_reverted" || h.type === "sync_confirmed")
    const verEv = [...hist]
      .reverse()
      .find((h) => h.type === "recovery_verified" || h.type === "verification_failed")
    const latestPr = prs.length > 0 ? prs[prs.length - 1] : null
    const verObj = (verEv?.payload as Record<string, unknown> | undefined)?.verification as
      | { cause_removed?: boolean; symptom_resolved?: boolean; held_for_minutes?: number }
      | undefined
    return { sagaEvents: sEvents, prRecord: latestPr, controllerEvents: ctl, latestVerification: verObj ?? null }
  }, [detail?.history])

  const buildPlanMut = useMutation({
    mutationFn: (requested?: string[]) =>
      createIncidentPlan(incidentId, {
        actions: requested && requested.length > 0 ? requested : null,
        rationale: customActionsText.trim() ? `Operator requested: ${customActionsText}` : "Build recovery ladder plan",
      }),
    onSuccess: (created) => {
      setApiError(null)
      setSelectedActionId(created.actions.find((a) => a.requires_approval)?.id ?? created.actions[0]?.id ?? null)
      setLastOutcomeMsg(`Built plan ${created.id} (${created.actions.length} steps).`)
      void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.incident(incidentId) })
    },
    onError: (err) => {
      setApiError(normalizeApiError(err))
    },
  })

  const approvalMut = useMutation({
    mutationFn: (decision: "approve" | "reject" | "escalate") => {
      if (!plan) throw new Error("No plan available")
      let parsedArgs: Record<string, unknown> | null = null
      if (decision === "approve" && editingArgs) {
        parsedArgs = JSON.parse(argsJsonText || "{}") as Record<string, unknown>
      }
      return submitPlanApproval(incidentId, {
        plan_id: plan.id,
        action_id: selectedAction?.id ?? null,
        decision,
        edited_args: parsedArgs,
        rationale: rationale.trim(),
      })
    },
    onSuccess: (res, decision) => {
      setApiError(null)
      setEditingArgs(false)
      setRationale("")
      setLastOutcomeMsg(`Recorded decision '${decision}' — status is now ${String(res.result.status ?? "updated")}.`)
      void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.incident(incidentId) })
    },
    onError: (err) => {
      setApiError(normalizeApiError(err))
    },
  })

  const patchMut = useMutation({
    mutationFn: (payload: { severity?: "SEV-1" | "SEV-2" | "SEV-3"; status?: "NEEDS_REVIEW" }) =>
      patchIncident(incidentId, {
        severity: payload.severity ?? null,
        status: payload.status ?? null,
        reason: sevEditReason.trim(),
      }),
    onSuccess: (inc) => {
      setApiError(null)
      setSevEditReason("")
      setLastOutcomeMsg(`Updated incident ${inc.id} (${inc.severity}, ${inc.status}).`)
      void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.incident(incidentId) })
      void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.history(incidentId) })
    },
    onError: (err) => {
      setApiError(normalizeApiError(err))
    },
  })

  const executeMut = useMutation({
    mutationFn: () => {
      if (!plan || !selectedAction) throw new Error("Select a plan action first")
      return executePlanAction(incidentId, {
        plan_id: plan.id,
        action_id: selectedAction.id,
        action: selectedAction.action,
        target: selectedAction.target,
        actor: SEEDED_ACTORS[role],
        idempotency_key: idempotencyKey.trim(),
      })
    },
    onSuccess: ({ data: res, replayed }) => {
      setApiError(null)
      setLastOutcomeMsg(
        replayed
          ? `Idempotent replay (HTTP 200): action ${String(res.action)} already dispatched cleanly.`
          : `Queued ${String(res.action)} (${String(res.idempotency_key)}) via transactional outbox.`
      )
      void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.incident(incidentId) })
      void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.history(incidentId) })
    },
    onError: (err) => setApiError(normalizeApiError(err)),
  })

  const verifyMut = useMutation({
    mutationFn: (outcome: "recorded" | "not_recovered") =>
      submitVerification(incidentId, { outcome, rationale: verifyRationale.trim() }),
    onSuccess: (res) => {
      setApiError(null)
      setVerifyRationale("")
      setLastOutcomeMsg(
        `Verification recorded: status ${String(res.status)}${res.escalated ? " (escalated after 2nd failure)" : ""}.`
      )
      void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.incident(incidentId) })
      void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.history(incidentId) })
    },
    onError: (err) => setApiError(normalizeApiError(err)),
  })

  const closeMut = useMutation({
    mutationFn: (recovery: "recovered" | "partially_recovered" | "not_recovered") =>
      closeIncident(incidentId, { recovery, rationale: lifecycleReason.trim() }),
    onSuccess: (res) => {
      setApiError(null)
      setLifecycleReason("")
      setLastOutcomeMsg(
        `Closed incident (${String(res.status)}): error budget ${String(res.budget_consumed_pct ?? 0)}% consumed.`
      )
      void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.incident(incidentId) })
      void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.history(incidentId) })
    },
    onError: (err) => setApiError(normalizeApiError(err)),
  })

  const reopenMut = useMutation({
    mutationFn: () => reopenIncident(incidentId, { reason: lifecycleReason.trim() }),
    onSuccess: (res) => {
      setApiError(null)
      setLifecycleReason("")
      setLastOutcomeMsg(`Reopened incident (${String(res.status)}); prior closure preserved.`)
      void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.incident(incidentId) })
      void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.history(incidentId) })
    },
    onError: (err) => setApiError(normalizeApiError(err)),
  })

  const resumeMut = useMutation({
    mutationFn: () => resumeIncident(incidentId, { reason: lifecycleReason.trim() }),
    onSuccess: (res) => {
      setApiError(null)
      setLifecycleReason("")
      setLastOutcomeMsg(`Resumed escalated incident -> ${String(res.status)}.`)
      void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.incident(incidentId) })
      void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.history(incidentId) })
    },
    onError: (err) => setApiError(normalizeApiError(err)),
  })

  function handleDecision(decision: "approve" | "reject" | "escalate") {
    if (!rationale.trim()) {
      setApiError({
        status: 422,
        code: "VALIDATION_FAILED",
        message: "Rationale is required for every approval, edit, rejection, or escalation.",
        detail: { field: "rationale" },
      })
      return
    }
    if (decision === "approve" && editingArgs) {
      try {
        JSON.parse(argsJsonText || "{}")
      } catch {
        setApiError({
          status: 422,
          code: "VALIDATION_FAILED",
          message: "Edited action args must be valid JSON.",
          detail: { field: "edited_args" },
        })
        return
      }
    }
    setApiError(null)
    approvalMut.mutate(decision)
  }

  function startEditArgs() {
    if (!selectedAction) return
    setArgsJsonText(JSON.stringify(selectedAction.args ?? {}, null, 2))
    setEditingArgs(true)
  }

  const verdicts = selectedAction?.guard_verdicts ?? []
  const firstRefuseIdx = verdicts.findIndex((v) => v.verdict === "REFUSE")
  const approvalVerdict = verdicts.find((v) => v.guard === "approval" || v.verdict === "REQUIRE_APPROVAL")
  const approverRole = String(approvalVerdict?.details?.approver_role ?? "platform-engineer")
  const timeoutIso = typeof approvalVerdict?.details?.timeout_at === "string" ? approvalVerdict.details.timeout_at : null

  if (!incidentId) {
    return (
      <EmptyState
        title="Select an incident"
        next="Open an incident from Command Center or Scenarios to inspect its recovery ladder and safety chain."
      />
    )
  }

  if (detailLoading && !detail) {
    return <div className="h-64 animate-pulse rounded-lg bg-surface-2" role="status" aria-busy aria-label="Loading plan and safety checks" />
  }

  if (detailUnavailable || !incident) {
    return (
      <EmptyState
        title={`Plan & safety checks unavailable for ${incidentId}`}
        next="Verify the backend API is reachable and the incident exists."
      />
    )
  }

  return (
    <div className="space-y-4">
      {!embedded ? <Ground name="keyline" /> : null}

      {!embedded ? (
        <PageHeader
          eyebrow={`S6 · PLAN & SAFETY GATE · ${incidentId}`}
          title={
            <TwoVoice
              machine={`Safety gate held ${actions.length} step(s)`}
              human={
                plan?.approval_state === "approved"
                  ? "Approved for execution."
                  : `Awaiting ${approverRole} sign-off.`
              }
            />
          }
          lead={
            <span className="flex flex-wrap items-center gap-2 text-xs">
              <StateChip state={incident.status as IncidentState} />
              <span className="font-mono text-muted-2">Autonomy {effectiveAutonomy}</span>
              <EvidenceLabel kind="measured" />
            </span>
          }
        />
      ) : null}

      {killSwitchOn ? (
        <div
          role="alert"
          className="pattern-A8 m22-stop flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--danger)] px-4 py-3 text-sm font-semibold"
          style={{ color: "var(--danger)" }}
        >
          <span className="flex items-center gap-2">
            <KitIcon name="dp-kill" size={20} />
            Kill switch ON — all incidents at L0
          </span>
          <span className="font-mono text-xs">Writes suspended across all instances</span>
        </div>
      ) : null}

      {apiError ? (
        <Card
          ref={errorRef}
          role="alert"
          className="m24-stamp scroll-mt-24 border-[var(--danger)] bg-[var(--surface-2)]"
        >
          <CardHeader className="pb-2">
            <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-sm">
              <span className="flex items-center gap-2 voice-d">
                <KitIcon name={errorIcon(apiError.code)} size={20} />
                <span>{apiError.code}</span>
              </span>
              <Badge variant="outline" className="font-mono text-xs">
                HTTP {apiError.status || "ERR"}
              </Badge>
            </CardTitle>
            <CardDescription className="text-foreground">{apiError.message}</CardDescription>
          </CardHeader>
          {Object.keys(apiError.detail).length > 0 ? (
            <CardContent className="pt-0">
              <dl className="grid grid-cols-1 gap-1 rounded border border-line bg-[var(--surface)] p-2.5 font-mono text-xs sm:grid-cols-2">
                {Object.entries(apiError.detail).map(([k, v]) => (
                  <div key={k} className="flex flex-wrap gap-1.5">
                    <dt className="text-muted-2">{k}:</dt>
                    <dd className="break-all">{typeof v === "string" ? v : JSON.stringify(v)}</dd>
                  </div>
                ))}
              </dl>
            </CardContent>
          ) : null}
        </Card>
      ) : null}

      {lastOutcomeMsg ? (
        <div
          role="status"
          className="rounded-md border border-[var(--brand)] bg-[var(--surface-2)] px-3 py-2 text-xs font-medium voice-m"
        >
          {lastOutcomeMsg}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* C8: Ordered Recovery Ladder */}
        <Card className="lg:col-span-5">
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle className="flex items-center gap-2 text-base">
                <KitIcon name="dp-guard" size={20} className="text-brand" />
                Recovery Ladder ({plan?.id ?? "none"})
              </CardTitle>
              <EvidenceLabel kind="measured" />
            </div>
            <CardDescription>
              Least invasive steps run first; <span className="font-mono">escalate</span> always stays last.
              {plan?.edited_from ? (
                <span className="ml-1 font-mono text-xs voice-h">Edited from {plan.edited_from}</span>
              ) : null}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {actions.map((act, idx) => {
              const refused = act.guard_verdicts?.some((v) => v.verdict === "REFUSE")
              const selected = selectedAction?.id === act.id
              return (
                <button
                  key={act.id}
                  type="button"
                  onClick={() => {
                    setSelectedActionId(act.id)
                    setEditingArgs(false)
                  }}
                  className={cn(
                    "flex min-h-11 w-full flex-col gap-1.5 rounded-lg border p-3 text-left transition-colors",
                    selected
                      ? "border-[var(--brand)] bg-[var(--surface-2)]"
                      : "border-line hover:bg-[var(--surface-2)]"
                  )}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="flex items-center gap-2 text-sm font-semibold">
                      <span className="font-mono text-xs text-muted-2">#{idx + 1} · L{act.ladder_level}</span>
                      <span>{act.action}</span>
                    </span>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge variant="outline" className="font-mono text-[11px]">
                        {act.idempotency_class}
                      </Badge>
                      {refused ? (
                        <Badge variant="destructive" className="font-mono text-[11px]">
                          REFUSED
                        </Badge>
                      ) : act.requires_approval ? (
                        <Badge variant="outline" className="font-mono text-[11px] voice-h">
                          APPROVAL
                        </Badge>
                      ) : (
                        <Badge variant="outline" className="font-mono text-[11px] voice-m">
                          PASS
                        </Badge>
                      )}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-xs text-muted-2">
                    <span className="break-all">{act.target}</span>
                    <span>blast {act.blast_radius} svc · {act.reversibility ? "reversible" : "irreversible"}</span>
                  </div>
                </button>
              )
            })}

            <div className="space-y-2 border-t border-line pt-3">
              <div className="flex flex-col gap-2 sm:flex-row">
                <Input
                  value={customActionsText}
                  onChange={(e) => setCustomActionsText(e.target.value)}
                  placeholder="Optional actions CSV (e.g. roll_back)"
                  className="min-h-11 font-mono text-xs"
                  aria-label="Optional plan actions CSV"
                />
                <Button
                  type="button"
                  variant="outline"
                  disabled={buildPlanMut.isPending}
                  onClick={() => {
                    const list = customActionsText
                      .split(",")
                      .map((s) => s.trim())
                      .filter(Boolean)
                    buildPlanMut.mutate(list.length ? list : undefined)
                  }}
                  className="min-h-11 shrink-0"
                >
                  {buildPlanMut.isPending ? "Building..." : "Build plan"}
                </Button>
              </div>
            </div>
          </CardContent>
        </Card>

        {/* C7: Config-Ordered 8-Guard Safety Chain */}
        <Card className="dp-wm-corner-leaf lg:col-span-7">
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle className="flex items-center gap-2 text-base">
                <KitIcon name="dp-guard" size={20} className="text-brand" />
                Safety Chain Verdicts
                {selectedAction ? <span className="font-mono text-xs text-muted-2">({selectedAction.action})</span> : null}
              </CardTitle>
              <Badge variant="outline" className="font-mono text-xs">
                {verdicts.length} guard(s) checked
              </Badge>
            </div>
            <CardDescription>
              Every check emits a verdict in <span className="font-mono">config/safety_chain.yaml</span> order and stops at the first refusal.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            {verdicts.map((v, idx) => {
              const st = verdictStyle(v.verdict)
              const pastRefuse = firstRefuseIdx !== -1 && idx > firstRefuseIdx
              return (
                <div
                  key={`${v.guard}-${idx}`}
                  style={{ "--i": idx } as CSSProperties}
                  className={cn(
                    "m18-guard flex flex-col gap-1.5 rounded-md border border-line p-2.5 text-xs sm:flex-row sm:items-center sm:justify-between",
                    v.verdict === "REFUSE" && "border-[var(--danger)] bg-[var(--surface-2)]",
                    pastRefuse && "opacity-50"
                  )}
                >
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[11px] text-muted-2">G{idx + 1}</span>
                      <span className="font-mono font-semibold">{v.guard}</span>
                      <DecisionSourceTag source={guardSource(v)} />
                      {v.error_code ? (
                        <Badge variant="outline" className="font-mono text-[10px]">
                          {v.error_code}
                        </Badge>
                      ) : null}
                    </div>
                    <p className="text-muted-foreground">{v.reason}</p>
                    {typeof v.details?.changed_at_bst === "string" ? (
                      <p className="font-mono text-[11px] text-muted-2">
                        Last human touch: {v.details.changed_at_bst}
                        {v.details.principal ? ` by ${String(v.details.principal)}` : ""}
                      </p>
                    ) : null}
                  </div>
                  <span
                    className="shrink-0 font-mono text-xs font-semibold"
                    style={{ color: st.colorVar }}
                  >
                    {st.label}
                  </span>
                </div>
              )
            })}
          </CardContent>
        </Card>
      </div>

      {/* C12: GitOps Controller Ownership / Sync Window / Flux Card */}
      {gitopsConflict || controllerEvents.length > 0 ? (
        <Card className="border-[var(--accent)] bg-[var(--surface-2)]">
          <CardHeader className="pb-2">
            <CardTitle className="flex flex-wrap items-center gap-2 text-base">
              <KitIcon name="dp-self-heal" size={20} className="voice-h" />
              GitOps Controller State ·{" "}
              {String(gitopsConflict?.verdict.details?.controller ?? controllerEvents[controllerEvents.length - 1]?.actor ?? "argocd")}
            </CardTitle>
            <CardDescription>
              {gitopsConflict?.verdict.reason ??
                controllerEvents[controllerEvents.length - 1]?.note ??
                "GitOps controller reconciliation tracked for this target."}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="space-y-1 font-mono text-muted-2">
                <div>Path: {String(gitopsConflict?.verdict.details?.path ?? "infra/mesh")}</div>
                {gitopsConflict?.verdict.details?.end_bst ? (
                  <div className="flex items-center gap-1.5 voice-h">
                    <KitIcon name="dp-sync-window" size={16} />
                    Deny sync window active until {String(gitopsConflict.verdict.details.end_bst)}
                  </div>
                ) : null}
                {gitopsConflict?.verdict.details?.interval ? (
                  <div className="flex items-center gap-1.5 voice-m">
                    <KitIcon name="dp-interval" size={16} />
                    Reconcile interval: every {String(gitopsConflict.verdict.details.interval)}
                  </div>
                ) : null}
                {gitopsConflict?.verdict.details?.backoff_seconds ? (
                  <div>
                    Self-heal backoff:{" "}
                    {Array.isArray(gitopsConflict.verdict.details.backoff_seconds)
                      ? (gitopsConflict.verdict.details.backoff_seconds as unknown[]).join("s, ") + "s"
                      : "2s, 6s, 18s, 54s, 162s, 300s"}
                  </div>
                ) : null}
              </div>
              {gitopsConflict ? (
                <Button
                  type="button"
                  variant="outline"
                  disabled={buildPlanMut.isPending}
                  onClick={() => buildPlanMut.mutate(["circuit_break_single_route", "open_revert_pr", "escalate"])}
                  className="min-h-11 gap-1.5"
                >
                  <KitIcon name="dp-pull-request" size={16} />
                  Open Git Revert PR Plan
                </Button>
              ) : null}
            </div>

            {controllerEvents.length > 0 ? (
              <div className="space-y-1 border-t border-line pt-2 font-mono">
                {controllerEvents.map((ce) => (
                  <div key={ce.seq} className="flex flex-wrap items-center justify-between gap-2">
                    <span className={ce.type === "self_heal_reverted" ? "voice-h" : "voice-m"}>
                      {ce.type === "self_heal_reverted" ? "Self-heal reverted OOB drift" : "Sync confirmed"}:{" "}
                      {ce.note}
                    </span>
                    <BstTime iso={ce.ts} />
                  </div>
                ))}
              </div>
            ) : null}
          </CardContent>
        </Card>
      ) : null}

      {/* Git PR & Saga Progress Strip */}
      {(sagaEvents.length > 0 || prRecord) ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {sagaEvents.length > 0 ? (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center gap-2 text-base">
                  <KitIcon name="dp-saga" size={20} className="text-brand" />
                  Remediation Saga Strip
                </CardTitle>
                <CardDescription>
                  Idempotent step keys (&lt;saga_id&gt;:&lt;step&gt;) and automatic reverse compensation on failure.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-2 text-xs">
                {sagaEvents.map((se) => {
                  const isComp = se.type === "saga_compensated"
                  const p = (se.payload ?? {}) as Record<string, unknown>
                  return (
                    <div
                      key={se.seq}
                      className="flex flex-wrap items-center justify-between gap-2 rounded border border-line bg-[var(--surface-2)] p-2"
                    >
                      <span className="flex items-center gap-2 font-mono">
                        <KitIcon name={isComp ? "dp-revert" : "dp-saga"} size={16} className={isComp ? "voice-h" : "text-brand"} />
                        <span>{String(p.step_id ?? p.step ?? se.type)}</span>
                      </span>
                      <Badge variant="outline" className={cn("font-mono text-[10px]", isComp ? "voice-h" : "voice-m")}>
                        {isComp ? "COMPENSATED" : "DONE"}
                      </Badge>
                    </div>
                  )
                })}
              </CardContent>
            </Card>
          ) : null}

          {prRecord ? (
            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="flex items-center justify-between gap-2 text-base">
                  <span className="flex items-center gap-2">
                    <KitIcon name={prRecord.type === "pr_merged" ? "dp-merge" : "dp-pull-request"} size={20} className="text-brand" />
                    Git PR · {String((prRecord.payload as Record<string, unknown>)?.pr_id ?? "PR")}
                  </span>
                  <Badge variant="outline" className="font-mono text-[11px] voice-m">
                    {prRecord.type === "pr_merged" ? "MERGED" : "OPEN"}
                  </Badge>
                </CardTitle>
                <CardDescription>{String((prRecord.payload as Record<string, unknown>)?.title ?? prRecord.note ?? "")}</CardDescription>
              </CardHeader>
              <CardContent className="space-y-2 font-mono text-xs">
                {((prRecord.payload as Record<string, unknown>)?.branch) ? (
                  <div className="text-muted-2">Branch: {String((prRecord.payload as Record<string, unknown>).branch)}</div>
                ) : null}
                {((prRecord.payload as Record<string, unknown>)?.merge_commit) ? (
                  <div className="voice-m">Merge commit: {String((prRecord.payload as Record<string, unknown>).merge_commit)}</div>
                ) : null}
                {(() => {
                  const patch = (prRecord.payload as Record<string, unknown>)?.patch as
                    | { field?: string; before?: unknown; after?: unknown; preserved_records?: string[] }
                    | undefined
                  if (!patch) return null
                  return (
                    <div className="space-y-1.5 rounded border border-line bg-[var(--surface-2)] p-2.5">
                      <div>
                        {patch.field}: {JSON.stringify(patch.before)} → {JSON.stringify(patch.after)}
                      </div>
                      {patch.preserved_records && patch.preserved_records.length > 0 ? (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-muted-2">Preserved:</span>
                          {patch.preserved_records.map((rec) => (
                            <Badge key={rec} variant="outline" className="voice-h font-mono text-[10px]">
                              {rec}
                            </Badge>
                          ))}
                        </div>
                      ) : null}
                    </div>
                  )
                })()}
              </CardContent>
            </Card>
          ) : null}
        </div>
      ) : null}

      {/* C9: Exact-Args Approval & Escalation Gate */}
      <Card className="dp-lantern dp-wm-corner-leaf">
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <Sprite name="steam" size={20} play="loop" />
              Approval & Exact Args Gate
            </CardTitle>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="font-mono text-muted-2">Required role: {approverRole}</span>
              {timeoutIso ? (
                <span className="flex items-center gap-1 font-mono text-muted-2">
                  Timeout <BstTime iso={timeoutIso} />
                </span>
              ) : null}
            </div>
          </div>
          <CardDescription>
            Exact arguments are hashed; changing any argument re-runs the safety chain and logs a correction.
            Only Approve is filled amber.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {timeoutIso ? (
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--surface-2)]" aria-hidden="true">
              <div className="m21-hold h-full w-full" style={{ "--hold": "3000ms" } as CSSProperties} />
            </div>
          ) : null}

          {selectedAction ? (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="dp-caps text-muted-2">Target & exact args</span>
                  <Button type="button" variant="ghost" size="sm" className="min-h-11 px-3" onClick={editingArgs ? () => setEditingArgs(false) : startEditArgs}>
                    {editingArgs ? "Cancel edit" : "Edit args"}
                  </Button>
                </div>
                {editingArgs ? (
                  <Textarea
                    value={argsJsonText}
                    onChange={(e) => setArgsJsonText(e.target.value)}
                    rows={6}
                    className="font-mono text-xs"
                    aria-label="Edited action args JSON"
                  />
                ) : (
                  <pre className="overflow-x-auto rounded-md border border-line bg-[var(--surface-2)] p-3 font-mono text-xs">
                    {JSON.stringify({ target: selectedAction.target, args: selectedAction.args ?? {} }, null, 2)}
                  </pre>
                )}
              </div>

              <div className="space-y-3">
                <div className="space-y-1.5">
                  <label htmlFor="approval-rationale" className="text-xs font-medium text-muted-2">
                    Operator rationale (mandatory)
                  </label>
                  <Textarea
                    id="approval-rationale"
                    rows={3}
                    value={rationale}
                    onChange={(e) => setRationale(e.target.value)}
                    aria-invalid={apiError?.detail?.field === "rationale" && !rationale.trim()}
                    placeholder="Record why you approve, reject, or escalate these exact args..."
                  />
                </div>

                {role !== "platform-engineer" ? (
                  <p className="text-xs text-muted-foreground">
                    Acting as <span className="font-mono">{role}</span>. Server enforces{" "}
                    <span className="font-mono">platform-engineer</span> for approval submission.
                  </p>
                ) : null}

                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    disabled={approvalMut.isPending || !plan}
                    onClick={() => handleDecision("approve")}
                    className="min-h-11 gap-1.5 border-0 px-4 font-semibold bg-human"
                    style={{ backgroundColor: "var(--accent)", color: "var(--on-accent)" }}
                  >
                    <KitIcon name="dp-approve" size={16} />
                    {editingArgs ? "Save edit & Approve" : "Approve"}
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    disabled={approvalMut.isPending || !plan}
                    onClick={() => handleDecision("reject")}
                    className="min-h-11"
                  >
                    Reject
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    disabled={approvalMut.isPending || !plan}
                    onClick={() => handleDecision("escalate")}
                    className="min-h-11"
                  >
                    Escalate
                  </Button>
                </div>
              </div>
            </div>
          ) : null}

          {/* Severity override & NEEDS_REVIEW handoff (PATCH /incidents/{id}) */}
          <div className="flex flex-col gap-2 border-t border-line pt-3 sm:flex-row sm:items-center">
            <Input
              value={sevEditReason}
              onChange={(e) => setSevEditReason(e.target.value)}
              placeholder="Severity or review handoff reason (PATCH /incidents/{id})"
              className="min-h-11 text-xs"
              aria-label="Severity override reason"
            />
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                variant="outline"
                disabled={patchMut.isPending || !sevEditReason.trim()}
                onClick={() => patchMut.mutate({ severity: "SEV-2" })}
                className="min-h-11 text-xs"
              >
                Set SEV-2
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={patchMut.isPending || !sevEditReason.trim()}
                onClick={() => patchMut.mutate({ status: "NEEDS_REVIEW" })}
                className="min-h-11 text-xs"
              >
                Send to NEEDS_REVIEW
              </Button>
            </div>
          </div>

          {/* Idempotent Outbox Execution (POST /actions) */}
          {selectedAction ? (
            <div className="flex flex-col gap-2 border-t border-line pt-3 sm:flex-row sm:items-center">
              <Input
                value={idempotencyKey}
                onChange={(e) => setIdempotencyKey(e.target.value)}
                placeholder="Idempotency-Key (min 8 chars)"
                className="min-h-11 font-mono text-xs"
                aria-label="Execution idempotency key"
              />
              <Button
                type="button"
                variant="outline"
                disabled={executeMut.isPending || idempotencyKey.trim().length < 8}
                onClick={() => executeMut.mutate()}
                className="min-h-11 shrink-0 gap-1.5 text-xs"
              >
                <KitIcon name="dp-outbox" size={16} />
                {executeMut.isPending ? "Dispatching..." : `Execute ${selectedAction.action}`}
              </Button>
            </div>
          ) : null}
        </CardContent>
      </Card>

      {/* Verification & Incident Closure / Reopen / Resume */}
      <Card className="dp-wm-corner-leaf">
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <Sprite name="verify" size={20} play="once" />
              Verification & Incident Closure
            </CardTitle>
            <div className="flex items-center gap-2">
              {latestVerification?.cause_removed && latestVerification?.symptom_resolved ? (
                /* eslint-disable-next-line @next/next/no-img-element */
                <img src="/illustrations/A4.svg" alt="" width={40} height={28} className="h-7 w-auto text-brand" />
              ) : incident.status === "AWAITING_APPROVAL" || incident.status === "ESCALATED" ? (
                /* eslint-disable-next-line @next/next/no-img-element */
                <img src="/illustrations/A5.svg" alt="" width={40} height={28} className="h-7 w-auto text-human" />
              ) : null}
              <StateChip state={incident.status as IncidentState} />
            </div>
          </div>
          <CardDescription>
            Both cause removal and symptom resolution are required before closure. Reopen and Resume preserve audit history.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4 text-xs">
          {/* R12 Verification Split & Hold Countdown */}
          <div className="grid grid-cols-1 gap-2 rounded-lg border border-line bg-[var(--surface-2)] p-3 sm:grid-cols-3">
            <div className="space-y-0.5">
              <span className="dp-caps text-muted-2">Cause removed (R12)</span>
              <div className={cn("font-mono font-semibold", latestVerification?.cause_removed ? "voice-m" : "voice-h")}>
                {latestVerification ? (latestVerification.cause_removed ? "YES · root cause fixed" : "NO · held/pending") : "Pending"}
              </div>
            </div>
            <div className="space-y-0.5">
              <span className="dp-caps text-muted-2">Symptom resolved (R12)</span>
              <div className={cn("font-mono font-semibold", latestVerification?.symptom_resolved ? "voice-m" : "voice-d")}>
                {latestVerification ? (latestVerification.symptom_resolved ? "YES · SLI green" : "NO · breaching") : "Pending"}
              </div>
            </div>
            <div className="space-y-1">
              <span className="dp-caps text-muted-2">Hold timer (5m window)</span>
              <div className="font-mono num">{Number(latestVerification?.held_for_minutes ?? 0).toFixed(1)}m held</div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--surface)]" aria-hidden="true">
                <div className="m21-hold h-full w-full" style={{ "--hold": "3000ms" } as CSSProperties} />
              </div>
            </div>
          </div>

          <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
            <Input
              value={verifyRationale}
              onChange={(e) => setVerifyRationale(e.target.value)}
              placeholder="Verification observation rationale..."
              className="min-h-11 text-xs"
              aria-label="Verification rationale"
            />
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                variant="outline"
                disabled={verifyMut.isPending || !verifyRationale.trim()}
                onClick={() => verifyMut.mutate("recorded")}
                className="min-h-11 shrink-0"
              >
                Mark Verified
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={verifyMut.isPending || !verifyRationale.trim()}
                onClick={() => verifyMut.mutate("not_recovered")}
                className="min-h-11 shrink-0"
              >
                Mark Not Recovered
              </Button>
            </div>
          </div>

          <div className="flex flex-col gap-2 border-t border-line pt-3 sm:flex-row sm:items-center">
            <Input
              value={lifecycleReason}
              onChange={(e) => setLifecycleReason(e.target.value)}
              placeholder="Closure / reopen / resume rationale..."
              className="min-h-11 text-xs"
              aria-label="Closure or reopen rationale"
            />
            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                variant="outline"
                disabled={closeMut.isPending || !lifecycleReason.trim()}
                onClick={() => closeMut.mutate("recovered")}
                className="min-h-11 shrink-0"
              >
                Close incident
              </Button>
              {incident.status === "RESOLVED" ? (
                <Button
                  type="button"
                  variant="outline"
                  disabled={reopenMut.isPending || !lifecycleReason.trim()}
                  onClick={() => reopenMut.mutate()}
                  className="min-h-11 shrink-0"
                >
                  Reopen
                </Button>
              ) : null}
              {incident.status === "ESCALATED" ? (
                <Button
                  type="button"
                  variant="outline"
                  disabled={resumeMut.isPending || !lifecycleReason.trim()}
                  onClick={() => resumeMut.mutate()}
                  className="min-h-11 shrink-0"
                >
                  Resume
                </Button>
              ) : null}
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
