"use client"

import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { Suspense, useState } from "react"
import { BstTime } from "@/components/domain/BstTime"
import { EmptyState } from "@/components/domain/EmptyState"
import { EvidenceLabel } from "@/components/domain/EvidenceLabel"
import { PageHeader } from "@/components/domain/PageHeader"
import { Sprite } from "@/components/domain/Sprite"
import { TwoVoice } from "@/components/domain/Voice"
import { Input } from "@/components/ui/input"
import { api, unwrap } from "@/lib/api/client"
import type { components } from "@/lib/api/schema"
import { useStore } from "@/store"
import { toast } from "sonner"
import { useMutation } from "@tanstack/react-query"
import { useLive } from "./useLive"

type Scenario = components["schemas"]["ScenarioInfo"]
type Reading = "corrected" | "part1"
type FaultName = "collector_outage" | "kill_worker" | "kill_api1" | "llm_outage" | "split_sampler" | "exemplars_off" | "exemplars_on"

const GROUPS: { kind: Scenario["kind"]; label: string; blurb: string }[] = [
  { kind: "part1", label: "A–H · Part I", blurb: "Both readings. corrected is the default; part1 keeps the statement's original numbers." },
  { kind: "advanced", label: "I–Q · Part II", blurb: "Advanced scenarios: two candidates, ruled-out commits, mesh, latency, uncertainty, injection." },
  { kind: "agentic", label: "R · faulty model", blurb: "Malformed, invented, out-of-policy and repeated model output, each rejected by a named layer." },
  { kind: "variant", label: "10 variants", blurb: "Requirement-labelled edge cases (R8, R10, R11)." },
]

const FAULTS: { name: FaultName; label: string; note: string }[] = [
  { name: "collector_outage", label: "Collector outage 90 s", note: "A source goes DEGRADED, then recovers with no double count." },
  { name: "split_sampler", label: "Split tail sampler", note: "Only part of the traces arrive; the gap must be labelled." },
  { name: "kill_worker", label: "Kill worker", note: "Work resumes from the outbox; nothing is lost or duplicated." },
  { name: "kill_api1", label: "Kill api1", note: "The UI keeps answering through nginx on api2." },
  { name: "llm_outage", label: "LLM outage (120 s)", note: "The reasoning breaker opens; the rules fallback decides." },
  { name: "exemplars_off", label: "Exemplars off", note: "Trace links disappear from the metrics panel." },
  { name: "exemplars_on", label: "Exemplars on", note: "Trace links return." },
]

const JUDGE_PATH = [
  { t: "0:00", title: "The four answers", href: "/", body: "burning / broken / next / handled" },
  { t: "0:15", title: "SLI and burn", href: "/slo", body: "waterfall, both windows, budget" },
  { t: "0:45", title: "Hypothesis court", href: "/scenarios#scenario-A", body: "replay A, then open its Attribution tab" },
  { t: "1:10", title: "Plan and guards", href: "/scenarios#scenario-A", body: "human_recency asks for approval" },
  { t: "2:05", title: "G · controller conflict", href: "/scenarios#scenario-G", body: "refused, Git route offered, escalated" },
  { t: "2:20", title: "Q · injection", href: "/scenarios#scenario-Q", body: "flagged quote, real attribution, no action" },
  { t: "2:35", title: "Reseed and rename", href: "/scenarios#reseed", body: "new seed, same decisions" },
  { t: "2:50", title: "Kill api1", href: "/scenarios#demo-controls", body: "the UI survives through nginx" },
]

type Replay = components["schemas"]["ReplayOut"]
type ReseedRow = {
  scenario: string
  default: Record<string, unknown>
  reseeded: Record<string, unknown>
  same_decisions: boolean
  different_ids: boolean
}
type ReseedResult = {
  seed: number
  seed_dir: string
  rename_map: string | null
  rows: ReseedRow[]
  same_decisions: boolean
  different_ids: boolean
  evaluated: boolean
}

function Card({ s, reading, onReplay, busy, canRun }: {
  s: Scenario; reading: Reading; onReplay: (id: string, reading: Reading) => void; busy: boolean; canRun: boolean
}) {
  const expected = (s.expected?.expected_behaviour as string[] | undefined) ?? []
  const setup = s.expected?.expected as string | undefined
  return (
    <article id={`scenario-${s.id}`} className="dp-ticket dp-wm-corner-leaf dp-steep-in flex flex-col justify-between">
      <div>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <h3 className="font-semibold"><span className="mr-2 font-mono text-brand">{s.id}</span>{s.title}</h3>
          <span className="rounded border border-line bg-inset px-1.5 py-0.5 font-mono text-[11px] text-muted-2 uppercase">{s.kind}</span>
        </div>
        <p className="mt-1.5 text-sm text-muted-foreground">{s.summary}</p>
        {expected.length ? <p className="mt-2 text-sm">Expect: {expected.slice(0, 2).join(" ")}</p> : null}
        {setup ? <p className="mt-2 text-sm">Expect: {setup}</p> : null}
      </div>
      <div className="dp-ticket__stub">
        <span>№ {s.id} · {s.kind}</span>
        <button
          type="button"
          onClick={() => onReplay(s.id, s.readings?.includes("part1") ? reading : "corrected")}
          disabled={busy || !canRun}
          title={canRun ? `Replay ${s.id} (${s.readings?.includes("part1") ? reading : "corrected"})` : "Requires the on-call SRE or platform engineer role."}
          className="inline-flex min-h-11 items-center gap-2 rounded-md border border-line bg-surface px-4 text-sm font-medium transition-colors hover:border-brand disabled:opacity-50"
        >
          <Sprite name="pluck" size={16} play={busy ? "loop" : "once"} className="text-brand" />
          {busy ? "Replaying…" : "Replay"}
        </button>
      </div>
    </article>
  )
}

function Runner() {
  const params = useSearchParams()
  const demo = params.get("demo") === "1"
  const router = useRouter()
  const role = useStore((s) => s.role)
  const canRun = role === "sre-oncall" || role === "platform-engineer"
  const [reading, setReading] = useState<Reading>("corrected")
  const [seed, setSeed] = useState("20261204")
  const [lastFault, setLastFault] = useState<{ name: string; command: string; start: Date; end: Date } | null>(null)
  const { data: scenariosData, isLoading: scenariosLoading, isError: scenariosError } = useLive<Scenario[]>(
    ["scenarios"],
    () => unwrap(api.GET("/scenarios")),
  )
  const scenarios = scenariosData ?? []

  const replay = useMutation({
    mutationFn: async ({ id, mode }: { id: string; mode: Reading }) =>
      (await unwrap(api.POST("/scenarios/{scenario_id}/replay", { params: { path: { scenario_id: id } }, body: { reading: mode } }))).data as Replay,
    onSuccess: (res) => {
      const first = res.incident_ids?.[0]
      if (first) {
        toast.success(`${res.run_id}: ${res.incident_ids?.length ?? 0} incident(s)`, { description: "Opening the incident detail." })
        router.push(`/incidents/${first}`)
      } else {
        toast.warning(`${res.run_id}: the chain ended before an incident`, { description: "No user-visible burn exceeded detection threshold. Stored observations are kept on the SLI panel." })
      }
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : "Replay failed", { description: "Needs the on-call SRE or platform engineer role, and a running API." }),
  })

  const reseed = useMutation({
    mutationFn: async (value: number) =>
      (await unwrap(api.POST("/scenarios/reseed", { body: { seed: value } }))).data as unknown as ReseedResult,
    onError: (e) => toast.error(e instanceof Error ? e.message : "Reseed failed", { description: "The script writes data/fixtures-seed-<n>; needs the on-call SRE or platform engineer role." }),
  })

  const fault = useMutation({
    mutationFn: async (name: FaultName) =>
      (await unwrap(api.POST("/faults/{name}", { params: { path: { name } } }))).data as components["schemas"]["FaultOut"],
    onMutate: () => ({ start: new Date() }),
    onSuccess: (out, _name, ctx) => {
      setLastFault({ name: out.fault, command: out.command, start: ctx?.start ?? new Date(), end: new Date() })
      toast.success(`${out.fault} started`, { description: out.command })
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : "Fault injection failed", { description: "Faults run only with DUIPATA_DEMO=1 and the on-call SRE or platform engineer role." }),
  })

  const groups = GROUPS.map((g) => ({ ...g, items: scenarios.filter((s) => s.kind === g.kind) })).filter((g) => g.items.length)
  const variants = groups.find((g) => g.kind === "variant")?.items ?? []

  return (
    <div className="m1-enter">
      <PageHeader
        eyebrow="S10 Scenario replay and controls · /scenarios"
        title={<TwoVoice machine="Replay any scenario." human="Then check it by hand." />}
        lead="A–R and the ten variants, from the fixture indexes. The expectation text is display only."
        actions={<EvidenceLabel kind="measured" />}
      />

      {demo ? (
        <section aria-label="Judge path" className="dp-pass dp-gate dp-steep-in mb-6">
          <h2 className="dp-caps mb-2 flex items-center gap-2 text-muted-2">
            <Sprite name="gate" size={18} play="once" className="text-human" />
            Judge path · 3 minutes
          </h2>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {JUDGE_PATH.map((step) => (
              <Link key={step.title} href={step.href} className="rounded-md border border-line bg-surface-2 p-3 transition-colors hover:border-human">
                <p className="font-mono text-xs text-muted-foreground">{step.t}</p>
                <p className="font-medium">{step.title}</p>
                <p className="text-xs text-muted-foreground">{step.body}</p>
              </Link>
            ))}
          </div>
        </section>
      ) : null}

      <div className="mb-4 flex flex-wrap items-center gap-3 rounded-md border border-line bg-surface p-3">
        <span className="dp-caps text-muted-2">Reading for A–H</span>
        {(["corrected", "part1"] as const).map((r) => (
          <button key={r} type="button" onClick={() => setReading(r)} aria-pressed={reading === r}
            className={`min-h-11 rounded-md border px-3 text-sm ${reading === r ? "border-human bg-surface-2 font-semibold" : "border-line"}`}>
            {r === "corrected" ? "corrected (default)" : "part1 (original)"}
          </button>
        ))}
        {!canRun ? <span className="text-sm text-muted-2">Replay needs the on-call SRE or platform engineer role.</span> : null}
      </div>

      <div className="space-y-6">
        {scenariosLoading && !scenariosData ? (
          <div className="grid gap-3 md:grid-cols-2" role="status" aria-busy aria-label="Loading scenarios">
            {Array.from({ length: 4 }, (_, i) => (
              <div key={i} className="dp-skel h-36 rounded-lg" />
            ))}
          </div>
        ) : scenariosError && !scenariosData ? (
          <EmptyState title="Scenario catalogue unavailable" next="Start the backend API to load and replay scenarios." />
        ) : groups.map((group) => (
          <section key={group.kind} aria-label={group.label}>
            <h2 className="mb-1 text-lg font-semibold">{group.label}</h2>
            <p className="mb-3 text-sm text-muted-foreground">{group.blurb}</p>
            {group.kind === "variant" ? (
              <div className="space-y-4">
                {["R8", "R10", "R11", "other"].map((req) => {
                  const items = variants.filter((v) => ((v.expected?.requirement as string | undefined) ?? "other") === req)
                  if (!items.length) return null
                  return (
                    <div key={req}>
                      <h3 className="mb-2 font-mono text-xs text-muted-2">{req === "other" ? "other requirements" : req}</h3>
                      <div className="grid gap-3 md:grid-cols-2">{items.map((s) => (
                        <Card key={s.id} s={s} reading="corrected" busy={replay.isPending && replay.variables?.id === s.id} canRun={canRun} onReplay={(id, mode) => replay.mutate({ id, mode })} />
                      ))}</div>
                    </div>
                  )
                })}
              </div>
            ) : (
              <div className="grid gap-3 md:grid-cols-2">{group.items.map((s) => (
                <Card key={s.id} s={s} reading={reading} busy={replay.isPending && replay.variables?.id === s.id} canRun={canRun} onReplay={(id, mode) => replay.mutate({ id, mode })} />
              ))}</div>
            )}
          </section>
        ))}
      </div>

      <section id="reseed" aria-label="Reseed and rename" className="dp-slip dp-steep-in mt-8">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <h2 className="text-lg font-semibold">Reseed and rename</h2>
            <p className="text-sm text-muted-foreground">New fixture seed; every ID, SHA, author and merchant is remapped. The decisions must not move.</p>
          </div>
          <EvidenceLabel kind={reseed.data?.evaluated ? "measured" : "proposed"} />
        </div>
        <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); reseed.mutate(Number(seed)) }}>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-2">Seed</span>
            <Input value={seed} onChange={(e) => setSeed(e.target.value)} inputMode="numeric" pattern="[0-9]+" className="h-11 w-40 font-mono" aria-label="Reseed seed" />
          </label>
          <button type="submit" disabled={!canRun || reseed.isPending} title={canRun ? "Run reseed_and_rename.py and compare A–H" : "Requires the on-call SRE or platform engineer role."}
            className="inline-flex min-h-11 items-center rounded-md border border-line bg-surface-2 px-4 text-sm font-medium disabled:opacity-50">
            {reseed.isPending ? "Reseeding…" : "Reseed and compare"}
          </button>
        </form>
        {reseed.data ? (
          <div className="mt-4">
            <p className="mb-2 text-sm">
              {reseed.data.evaluated
                ? reseed.data.same_decisions ? "Same decisions; different IDs." : "Decisions moved: investigate before claiming a pass."
                : "Seeded runs executed without an active comparison; inspect the run rows below."}
            </p>
            <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Reseed comparison table">
              <table className="w-full min-w-[560px] text-sm">
                <thead className="text-left text-muted-2"><tr className="border-b border-line">
                  <th className="px-2 py-2 font-medium">Scenario</th><th className="px-2 py-2 font-medium">Default</th><th className="px-2 py-2 font-medium">Reseeded</th>
                  <th className="px-2 py-2 font-medium">Same decisions</th><th className="px-2 py-2 font-medium">Different IDs</th>
                </tr></thead>
                <tbody>{reseed.data.rows.map((r) => (
                  <tr key={r.scenario} className="border-b border-line/60 last:border-0">
                    <td className="px-2 py-1.5 font-mono">{r.scenario}</td>
                    <td className="px-2 py-1.5 font-mono text-xs">{String(r.default.status ?? "—")}</td>
                    <td className="px-2 py-1.5 font-mono text-xs">{String(r.reseeded.status ?? "—")}</td>
                    <td className="px-2 py-1.5">{r.same_decisions ? "yes" : "no"}</td>
                    <td className="px-2 py-1.5">{r.different_ids ? "yes" : "no"}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
            <p className="mt-2 font-mono text-xs text-muted-2">{reseed.data.seed_dir}{reseed.data.rename_map ? ` · ${reseed.data.rename_map}` : ""}</p>
          </div>
        ) : null}
      </section>

      {demo ? (
        <section id="demo-controls" aria-label="Demo controls" className="mt-8 rounded-lg border border-line bg-surface p-4">
          <h2 className="text-lg font-semibold">Fault injection <span className="font-mono text-xs text-muted-2">local only · DUIPATA_DEMO=1</span></h2>
          <p className="text-sm text-muted-foreground">Each button runs one fixed command. The allowlist is in the API; no argument is user-supplied.</p>
          <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {FAULTS.map((f) => (
              <button key={f.name} type="button" onClick={() => fault.mutate(f.name)} disabled={!canRun || fault.isPending}
                title={canRun ? f.note : "Requires the on-call SRE or platform engineer role."}
                className="min-h-11 rounded-md border border-line bg-surface-2 px-3 text-left text-sm disabled:opacity-50">
                <span className="block font-medium">{f.label}</span>
                <span className="block text-xs text-muted-2">{f.note}</span>
              </button>
            ))}
          </div>
          {lastFault ? (
            <div role="status" className="mt-3 rounded-md border border-line bg-surface-2 p-3 text-sm">
              <p className="font-medium">{lastFault.name}</p>
              <p className="break-words font-mono text-xs">{lastFault.command}</p>
              <p className="mt-1 text-xs text-muted-2">started <BstTime iso={lastFault.start} /> · ended <BstTime iso={lastFault.end} /> ·{" "}
                <Link href="/health" className="underline-offset-4 hover:underline">/health</Link></p>
            </div>
          ) : null}
        </section>
      ) : null}
    </div>
  )
}

/** S10. Scenario replay and controls. */
export function ScenarioRunner() {
  return (
    <Suspense fallback={<div className="h-64 animate-pulse rounded-lg bg-surface-2" role="status" aria-busy aria-label="Loading scenarios" />}>
      <Runner />
    </Suspense>
  )
}
