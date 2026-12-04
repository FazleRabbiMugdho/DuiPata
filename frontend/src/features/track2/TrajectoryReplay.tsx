"use client"

import { useEffect, useState } from "react"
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
  SampleTag,
  TwoVoice,
} from "@/components/domain"
import { LIVE_INTERVAL_MS } from "@/lib/api/query"
import type { components } from "@/lib/api/schema"
import { cn } from "@/lib/utils"
import { mocks } from "@/mocks"
import { useStore } from "@/store"
import { fetchTrack2Json } from "./api"

type TrajectoryStep = components["schemas"]["TrajectoryStep"]

export function TrajectoryReplay({ embedded }: { embedded?: boolean }) {
  const params = useParams<{ id?: string }>()
  const incidentId = params?.id ?? mocks.incident.id
  const queryClient = useQueryClient()
  const role = useStore((s) => s.role)
  const selectedSteps = useStore((s) => s.selectedTrajectoryStep)
  const replayPlaying = useStore((s) => s.replayPlaying)

  const [sampleMode, setSampleMode] = useState(false)
  const [actionMessage, setActionMessage] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  const canTakeOver = role === "sre-oncall" || role === "platform-engineer"

  const { data } = useQuery<TrajectoryStep[]>({
    queryKey: ["track2", "trajectory", incidentId],
    queryFn: async () => {
      try {
        const res = await fetchTrack2Json<TrajectoryStep[]>(`/incidents/${incidentId}/trajectory`)
        if (res.length > 0) {
          setSampleMode(false)
          return res
        }
        setSampleMode(true)
        return mocks.trajectory
      } catch {
        setSampleMode(true)
        return mocks.trajectory
      }
    },
    refetchInterval: LIVE_INTERVAL_MS,
  })

  const steps = data ?? mocks.trajectory
  const rawIndex = selectedSteps[incidentId] ?? Math.max(0, steps.length - 1)
  const activeIndex = steps.length > 0 ? Math.min(Math.max(0, rawIndex), steps.length - 1) : 0
  const activeStep = steps[activeIndex] ?? null

  const setActiveIndex = (idx: number) => {
    const clamped = Math.min(Math.max(0, idx), Math.max(0, steps.length - 1))
    useStore.setState((s) => ({
      selectedTrajectoryStep: { ...s.selectedTrajectoryStep, [incidentId]: clamped },
    }))
  }

  useEffect(() => {
    if (!replayPlaying || steps.length <= 1) return
    const timer = window.setInterval(() => {
      useStore.setState((s) => {
        const cur = s.selectedTrajectoryStep[incidentId] ?? 0
        if (cur >= steps.length - 1) {
          return { replayPlaying: false }
        }
        return {
          selectedTrajectoryStep: { ...s.selectedTrajectoryStep, [incidentId]: cur + 1 },
        }
      })
    }, 1100)
    return () => window.clearInterval(timer)
  }, [incidentId, replayPlaying, steps.length])

  const runMutation = useMutation({
    mutationFn: async () =>
      await fetchTrack2Json<{ incident_id: string; queued: boolean; version: number }>(
        `/incidents/${incidentId}/agent/run`,
        { method: "POST" },
      ),
    onSuccess: (res) => {
      setActionError(null)
      setActionMessage(`Queued bounded agent run v${res.version} via outbox.`)
      void queryClient.invalidateQueries({ queryKey: ["track2", "trajectory", incidentId] })
    },
    onError: (err: unknown) => {
      setActionError(err instanceof Error ? err.message : "Failed to queue agent run")
    },
  })

  const takeoverMutation = useMutation({
    mutationFn: async () =>
      await fetchTrack2Json<{ incident_id: string; taken_over: boolean; by: string }>(
        `/incidents/${incidentId}/agent/takeover`,
        { method: "POST", body: JSON.stringify({ reason: "Human operator took control during replay inspection" }) },
      ),
    onSuccess: (res) => {
      setActionError(null)
      setActionMessage(`Takeover recorded by ${res.by}; agent will stop before its next step.`)
      useStore.setState({ replayPlaying: false })
      void queryClient.invalidateQueries({ queryKey: ["track2", "trajectory", incidentId] })
    },
    onError: (err: unknown) => {
      setActionError(err instanceof Error ? err.message : "Failed to trigger takeover")
    },
  })

  const stepRejected = Boolean(activeStep?.guardrail_decisions?.some((g) => g.verdict === "reject"))
  const stepInjectionFlagged = Boolean(
    activeStep?.guardrail_decisions?.some(
      (g) =>
        g.verdict === "flag" ||
        g.layer === "input" && g.reason.toLowerCase().includes("injection"),
    ),
  )

  return (
    <div
      className={cn("space-y-6", !embedded && "dp-wm-terrace")}
      onKeyDown={(e) => {
        if (steps.length === 0) return
        if (e.key === "ArrowLeft") {
          e.preventDefault()
          setActiveIndex(activeIndex - 1)
        } else if (e.key === "ArrowRight") {
          e.preventDefault()
          setActiveIndex(activeIndex + 1)
        }
      }}
    >
      {!embedded ? (
        <>
          <Ground name="timing" />
          <PageHeader
            eyebrow={`S7 Agent Trajectory Replay · ${incidentId}`}
            title={<TwoVoice machine="Every step is kept." human="Any step can be replayed." />}
            lead="Bounded tool loop with five out-of-model guardrail layers, step budgets, and immediate human takeover."
            actions={sampleMode ? <SampleTag /> : undefined}
          />
        </>
      ) : sampleMode ? (
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <SampleTag />
          <span>Showing bundled sample trajectory for {incidentId}.</span>
        </div>
      ) : null}

      {/* Controls bar: Replay transport (M26) + Run agent / Take over */}
      <section aria-label="Trajectory replay controls" className="dp-card space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setActiveIndex(activeIndex - 1)}
              disabled={activeIndex <= 0}
              className="dp-btn dp-btn--ghost min-h-11 disabled:opacity-40"
              aria-label="Previous step"
            >
              Prev
            </button>
            <button
              type="button"
              onClick={() => {
                if (!replayPlaying && activeIndex >= steps.length - 1) setActiveIndex(0)
                useStore.setState({ replayPlaying: !replayPlaying })
              }}
              disabled={steps.length <= 1}
              className="dp-btn min-h-11"
            >
              <KitIcon name="dp-replay" size={16} />
              {replayPlaying ? "Pause replay" : "Play replay"}
            </button>
            <button
              type="button"
              onClick={() => setActiveIndex(activeIndex + 1)}
              disabled={activeIndex >= steps.length - 1}
              className="dp-btn dp-btn--ghost min-h-11 disabled:opacity-40"
              aria-label="Next step"
            >
              Next
            </button>
            <span className="font-mono text-xs text-muted-foreground px-2">
              Step {steps.length > 0 ? activeIndex + 1 : 0} / {steps.length}
            </span>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={sampleMode || runMutation.isPending}
              onClick={() => runMutation.mutate()}
              className="dp-btn min-h-11 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <KitIcon name="dp-agent" size={16} />
              Run agent
            </button>
            <button
              type="button"
              disabled={!canTakeOver || sampleMode || takeoverMutation.isPending}
              onClick={() => takeoverMutation.mutate()}
              className="dp-btn min-h-11 border-human text-human disabled:cursor-not-allowed disabled:opacity-50"
            >
              <KitIcon name="dp-human" size={16} />
              Take over
            </button>
          </div>
        </div>

        {!canTakeOver ? (
          <p className="text-xs text-muted-foreground">
            Human takeover requires <code>sre-oncall</code> or <code>platform-engineer</code> role (current: <code>{role}</code>).
          </p>
        ) : null}
        {actionError ? <p className="text-xs text-sev-1">{actionError}</p> : null}
        {actionMessage ? <p className="text-xs text-brand">{actionMessage}</p> : null}

        {steps.length > 1 ? (
          <div className="space-y-1">
            <label htmlFor="trajectory-scrubber" className="sr-only">
              Scrub trajectory step
            </label>
            <input
              id="trajectory-scrubber"
              type="range"
              min={0}
              max={steps.length - 1}
              value={activeIndex}
              onChange={(e) => setActiveIndex(Number(e.target.value))}
              className="w-full min-h-11 accent-brand cursor-pointer"
            />
          </div>
        ) : null}
      </section>

      {steps.length === 0 || !activeStep ? (
        <EmptyState
          title="No agent trajectory steps yet"
          next="Trigger a bounded agent run when ready; every tool call and guardrail verdict appears here."
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-3">
          {/* Step Timeline */}
          <section aria-label="Agent step timeline" className="dp-card dp-wm-replay space-y-3">
            <h2 className="dp-card__title">Flight Recorder ({steps.length} steps)</h2>
            <ol className="dp-traj">
              {steps.map((st, idx) => {
                const hasReject = st.guardrail_decisions?.some((g) => g.verdict === "reject")
                const hasFlag = st.guardrail_decisions?.some((g) => g.verdict === "flag")
                const isSelected = idx === activeIndex
                const rAttr = hasReject ? "reject" : (st.role as string) === "human" ? "human" : undefined
                return (
                  <li key={`${st.step}-${idx}`} data-r={rAttr}>
                    <span className="dp-traj__dot">
                      <KitIcon name={hasReject ? "dp-refused" : hasFlag ? "dp-injection" : "dp-agent"} size={16} />
                    </span>
                    <button
                      type="button"
                      onClick={() => setActiveIndex(idx)}
                      className={cn(
                        "min-h-11 w-full rounded border px-2.5 py-1.5 text-left transition-colors",
                        isSelected
                          ? "border-human bg-surface-2"
                          : "border-transparent hover:border-line hover:bg-surface-2/60",
                      )}
                    >
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-mono text-xs font-semibold text-ink">#{st.step}</span>
                        <code className="text-xs text-brand">{st.tool ?? "no-tool"}</code>
                        <span className="rounded border border-line px-1 font-mono text-[10px] text-muted-foreground">
                          {st.role}
                        </span>
                      </div>
                      <span className="dp-traj__note line-clamp-2">{st.reasoning_summary}</span>
                    </button>
                    <span className="dp-traj__meta">
                      {st.duration_ms}ms
                    </span>
                  </li>
                )
              })}
            </ol>
          </section>

          {/* Active Step Inspector */}
          <section
            aria-label="Selected trajectory step details"
            className={cn(
              "dp-card lg:col-span-2 space-y-4",
              stepRejected && "dp-card--refused pattern-A8",
            )}
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="dp-caps text-muted-2">Step #{activeStep.step} · Role: {activeStep.role}</p>
                <h2 className="mt-1 font-mono text-lg font-semibold text-ink">
                  Tool: {activeStep.tool ?? "none (terminal step)"}
                </h2>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {stepRejected ? <DecisionSourceTag source="system_refused" /> : <DecisionSourceTag source="ai_proposed" />}
                <EvidenceLabel kind="measured" />
                {activeStep.ts ? <BstTime iso={activeStep.ts} className="text-xs text-muted-foreground" /> : null}
              </div>
            </div>

            {stepInjectionFlagged ? (
              <div
                role="status"
                className="flex items-start gap-3 rounded border-2 border-dashed border-human bg-surface-2 p-3"
              >
                <KitIcon name="dp-injection" size={20} className="mt-0.5 shrink-0 text-human" />
                <div className="text-xs space-y-1">
                  <p className="font-semibold text-ink">Untrusted Data — Prompt Injection Quarantined</p>
                  <p className="text-muted-foreground">
                    Input guardrail flagged instruction-like text from external logs, commit messages, or span attributes and treated it purely as untrusted data.
                  </p>
                </div>
              </div>
            ) : null}

            <div className="rounded border border-line bg-surface-2 p-3 space-y-1">
              <p className="dp-caps text-muted-2">Reasoning summary</p>
              <p className="text-sm text-ink">{activeStep.reasoning_summary}</p>
            </div>

            {/* Guardrail Decisions */}
            <div className="space-y-2">
              <p className="dp-caps text-muted-2">Guardrail Layer Verdicts (5 layers outside the model)</p>
              <div className="space-y-2">
                {(activeStep.guardrail_decisions ?? []).map((gd, gIdx) => (
                  <div
                    key={`${gd.layer}-${gIdx}`}
                    className={cn(
                      "flex flex-wrap items-center justify-between gap-2 rounded border px-3 py-2 text-xs",
                      gd.verdict === "reject" && "border-sev-1 bg-sev-1-bg pattern-A8",
                      gd.verdict === "flag" && "border-human bg-surface-2",
                      gd.verdict === "allow" && "border-line bg-surface",
                    )}
                  >
                    <div className="flex items-center gap-2">
                      <span className="font-mono font-semibold uppercase text-ink">[{gd.layer}]</span>
                      <span className="text-muted-foreground">{gd.reason}</span>
                    </div>
                    <span
                      className={cn(
                        "rounded border px-2 py-0.5 font-mono text-[11px] font-semibold uppercase",
                        gd.verdict === "reject" && "border-sev-1 text-sev-1",
                        gd.verdict === "flag" && "border-human text-human",
                        gd.verdict === "allow" && "border-brand text-brand",
                      )}
                    >
                      {gd.verdict}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            {/* Collapsible JSON Args & Digest */}
            <details open className="rounded border border-line bg-surface-2 p-3 text-xs">
              <summary className="cursor-pointer font-mono font-semibold text-ink">
                Tool Arguments & Verification Digests
              </summary>
              <pre className="mt-2 overflow-x-auto font-mono text-[11px] leading-relaxed text-ink">
                {JSON.stringify(activeStep.args ?? {}, null, 2)}
              </pre>
              <div className="mt-3 grid gap-1 border-t border-line pt-2 font-mono text-[11px] text-muted-foreground">
                <div>input_digest: {activeStep.input_digest}</div>
                <div>result_digest: {activeStep.result_digest ?? "none"}</div>
              </div>
            </details>

            {/* Step resource usage */}
            <div className="flex flex-wrap items-center gap-4 border-t border-line pt-3 font-mono text-xs text-muted-foreground">
              <span>Duration: {activeStep.duration_ms} ms</span>
              <span>Tokens in: {activeStep.tokens_in}</span>
              <span>Tokens out: {activeStep.tokens_out}</span>
              <EvidenceLabel kind="measured" />
            </div>
          </section>
        </div>
      )}
    </div>
  )
}
