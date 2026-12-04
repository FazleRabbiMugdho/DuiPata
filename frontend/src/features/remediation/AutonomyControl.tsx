"use client"

import { useState } from "react"
import { useParams } from "next/navigation"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { KitIcon } from "@/components/domain"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { cn } from "@/lib/utils"
import { useStore } from "@/store"
import {
  TRACK3_KEYS,
  fetchAutonomy,
  normalizeApiError,
  updateAutonomy,
  type AutonomyLevel,
  type AutonomyState,
} from "@/store/slices/remediation"

const LEVELS: { id: AutonomyLevel; short: string; desc: string }[] = [
  { id: "L0", short: "Observe", desc: "Observe only — all write actions refused." },
  { id: "L1", short: "Approve", desc: "Plan & check safety; human approves exact args." },
  { id: "L2", short: "Scoped", desc: "Low-risk reversibles auto-run; rest need approval." },
  { id: "L3", short: "Auto", desc: "L3 circuit-break/shed auto-runs; guards still enforce." },
]

const FALLBACK_AUTONOMY: AutonomyState = {
  default: "L1",
  per_incident: {},
  kill_switch: false,
}

/**
 * Autonomy level control (R5, L0-L3).
 * Preserves role="status" and aria-label matching /Autonomy level/ across every route.
 */
export function AutonomyControl({ embedded = false }: { embedded?: boolean } = {}) {
  const params = useParams<{ id?: string }>()
  const incidentId = typeof params?.id === "string" ? params.id : undefined
  const role = useStore((s) => s.role)
  const queryClient = useQueryClient()

  const [open, setOpen] = useState(false)
  const [rationale, setRationale] = useState("")
  const [scopeIncidentOnly, setScopeIncidentOnly] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  const { data } = useQuery({
    queryKey: TRACK3_KEYS.autonomy,
    queryFn: fetchAutonomy,
    retry: false,
    staleTime: 10_000,
  })

  const state = data ?? FALLBACK_AUTONOMY
  const perIncLevel = incidentId ? (state.per_incident?.[incidentId] as AutonomyLevel | undefined) : undefined
  const effectiveLevel: AutonomyLevel = state.kill_switch ? "L0" : (perIncLevel ?? state.default)
  const canEdit = (role === "sre-oncall" || role === "platform-engineer") && !state.kill_switch

  const mutation = useMutation({
    mutationFn: updateAutonomy,
    onSuccess: (updated) => {
      queryClient.setQueryData(TRACK3_KEYS.autonomy, updated)
      if (incidentId) {
        void queryClient.invalidateQueries({ queryKey: TRACK3_KEYS.incident(incidentId) })
      }
      setErrorMsg(null)
      setRationale("")
      setOpen(false)
    },
    onError: (err) => {
      const norm = normalizeApiError(err)
      setErrorMsg(norm ? `${norm.code}: ${norm.message}` : "Failed to update autonomy")
    },
  })

  function handleSelectLevel(level: AutonomyLevel) {
    setErrorMsg(null)
    mutation.mutate({
      level,
      incident_id: scopeIncidentOnly && incidentId ? incidentId : null,
      rationale: rationale.trim() || `Operator set autonomy to ${level}`,
    })
  }

  return (
    <>
      <div
        role={embedded ? undefined : "status"}
        aria-label={
          embedded
            ? `Scenario autonomy setting ${effectiveLevel}${state.kill_switch ? " (kill switch active)" : ""}`
            : `Autonomy level ${effectiveLevel}${state.kill_switch ? " (kill switch active)" : ""}`
        }
        className="flex items-center gap-1"
      >
        <Button
          type="button"
          variant="outline"
          onClick={() => {
            setErrorMsg(null)
            setOpen(true)
          }}
          className={cn(
            "h-11 min-h-11 gap-2 border-line bg-surface px-3 text-xs font-medium hover:bg-surface-2",
            state.kill_switch && "border-[var(--danger)] text-[var(--danger)]"
          )}
        >
          <KitIcon name="dp-autonomy" size={16} className={state.kill_switch ? "text-[var(--danger)]" : "text-brand"} />
          <span className="font-mono num">{effectiveLevel}</span>
          <span className="hidden text-muted-2 sm:inline">
            {state.kill_switch ? "Kill switch ON" : perIncLevel ? "Incident" : "Autonomy"}
          </span>
        </Button>
      </div>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <KitIcon name="dp-autonomy" size={20} className="text-brand" />
              Autonomy Level ({effectiveLevel})
            </DialogTitle>
            <DialogDescription>
              Global default is <strong className="font-mono">{state.default}</strong>.
              {incidentId ? ` Viewing incident ${incidentId}.` : " Applies to all active incidents."}
            </DialogDescription>
          </DialogHeader>

          <div className="dp-terrace" aria-hidden>
            {LEVELS.map((lvl, idx) => (
              <div
                key={lvl.id}
                data-active={effectiveLevel === lvl.id}
                style={{ height: `${(idx + 1) * 25}%` }}
              >
                {lvl.id}
              </div>
            ))}
          </div>

          {state.kill_switch ? (
            <div
              className="rounded-md border p-3 text-xs font-medium"
              style={{
                borderColor: "var(--danger)",
                backgroundColor: "color-mix(in oklab, var(--danger) 12%, transparent)",
                color: "var(--danger)",
              }}
            >
              Kill switch is ON — every incident is held at L0 until cleared by On-call SRE.
            </div>
          ) : null}

          {!canEdit && !state.kill_switch ? (
            <p className="text-xs text-muted-foreground">
              Current role <span className="font-mono">{role}</span> is read-only. Switch to{" "}
              <span className="font-mono">sre-oncall</span> or <span className="font-mono">platform-engineer</span> to change autonomy.
            </p>
          ) : null}

          {incidentId ? (
            <label className="flex min-h-11 cursor-pointer items-center gap-2 rounded-md border border-line px-3 py-2 text-xs">
              <input
                type="checkbox"
                checked={scopeIncidentOnly}
                onChange={(e) => setScopeIncidentOnly(e.target.checked)}
                className="size-4"
              />
              <span>
                Override only incident <span className="font-mono">{incidentId}</span>
                {perIncLevel ? ` (currently ${perIncLevel})` : ""}
              </span>
            </label>
          ) : null}

          <div className="space-y-1.5">
            <label htmlFor="autonomy-rationale" className="text-xs font-medium text-muted-2">
              Change rationale (recorded on audit stream)
            </label>
            <Input
              id="autonomy-rationale"
              value={rationale}
              onChange={(e) => setRationale(e.target.value)}
              placeholder="e.g. Verified canary stability in staging"
              className="min-h-11"
            />
          </div>

          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2" role="radiogroup" aria-label="Select autonomy level">
            {LEVELS.map((lv) => {
              const active = effectiveLevel === lv.id
              return (
                <button
                  key={lv.id}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  disabled={!canEdit || mutation.isPending}
                  onClick={() => handleSelectLevel(lv.id)}
                  className={cn(
                    "flex min-h-11 flex-col items-start rounded-md border p-2.5 text-left text-xs transition-colors disabled:opacity-50",
                    active ? "border-[var(--brand)] bg-[var(--surface-2)]" : "border-line hover:bg-[var(--surface-2)]"
                  )}
                >
                  <span className="flex w-full items-center justify-between font-mono font-semibold">
                    <span>
                      {lv.id} · {lv.short}
                    </span>
                    {active ? <span className="voice-m">active</span> : null}
                  </span>
                  <span className="mt-1 text-muted-foreground">{lv.desc}</span>
                </button>
              )
            })}
          </div>

          {errorMsg ? (
            <p role="alert" className="text-xs font-medium" style={{ color: "var(--danger)" }}>
              {errorMsg}
            </p>
          ) : null}

          <DialogFooter showCloseButton />
        </DialogContent>
      </Dialog>
    </>
  )
}
