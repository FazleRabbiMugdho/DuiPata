"use client"

import Link from "next/link"
import { useMemo, useState, type ReactNode } from "react"
import { BstTime } from "@/components/domain/BstTime"
import { EmptyState } from "@/components/domain/EmptyState"
import { EvidenceLabel } from "@/components/domain/EvidenceLabel"
import { PageHeader } from "@/components/domain/PageHeader"
import { SeverityBadge } from "@/components/domain/SeverityBadge"
import { StateChip, type IncidentState } from "@/components/domain/StateChip"
import { Term } from "@/components/domain/Term"
import { TwoVoice } from "@/components/domain/Voice"
import { api, unwrap } from "@/lib/api/client"
import type { components } from "@/lib/api/schema"
import { minutesAgo } from "@/lib/time"
import { useLive } from "./useLive"

type Incident = components["schemas"]["Incident"]
type Sli = components["schemas"]["SliResult"]

const SEVERITY_ORDER = ["SEV-1", "SEV-2", "SEV-3", "UNATTRIBUTED"]
const HANDLED = /refus|block|hold|escalat|revers|kill_switch/i

/** The single next human action, chosen from the incident state (display only; the server owns the workflow). */
const NEXT: Record<string, string> = {
  DETECTED: "On-call SRE: confirm the page and open the incident",
  ATTRIBUTING: "On-call SRE: keep the court open until a cause is supported",
  ATTRIBUTED: "Service owner: confirm or correct the attribution",
  NEEDS_REVIEW: "Service owner: supply the missing evidence, then re-run",
  PLANNING: "Platform engineer: review the proposed plan",
  AWAITING_APPROVAL: "Platform engineer: review the approval",
  EXECUTING: "Platform engineer: watch the saga, do not re-submit",
  VERIFYING: "On-call SRE: close once the hold clears",
  RESOLVED: "Nothing: close the loop with a PIR",
  ESCALATED: "On-call SRE: take the incident over by hand",
}

const pct = (v?: number | null) => `${((v ?? 0) * 100).toFixed(1)}%`
const num = (v?: number | null) => new Intl.NumberFormat("en-GB").format(v ?? 0)
function Answer({ question, children, kind }: { question: string; children: ReactNode; kind: "simulated" | "measured" | "proposed" | "implemented" }) {
  return (
    <section aria-label={question} className="min-w-0 rounded-lg border border-line bg-surface p-4">
      <div className="mb-2 flex items-start justify-between gap-2">
        <h2 className="dp-caps text-muted-2">{question}</h2>
        <EvidenceLabel kind={kind} />
      </div>
      <div className="min-w-0 space-y-1 text-sm">{children}</div>
    </section>
  )
}

export function CommandCenter() {
  const incidents = useLive<Incident[]>(["incidents"], () => unwrap(api.GET("/incidents")))
  const [sort, setSort] = useState<{ key: "severity" | "age"; dir: 1 | -1 }>({ key: "severity", dir: 1 })
  const rows = useMemo(() => {
    const list = incidents.data ?? []
    return [...list].sort((a, b) => {
      if (sort.key === "severity") {
        const diff = (SEVERITY_ORDER.indexOf(a.severity) - SEVERITY_ORDER.indexOf(b.severity)) * sort.dir
        if (diff !== 0) return diff
        return Date.parse(b.updated_at ?? "") - Date.parse(a.updated_at ?? "")
      }
      return (Date.parse(a.updated_at ?? "") - Date.parse(b.updated_at ?? "")) * sort.dir
    })
  }, [incidents.data, sort])

  const top = rows[0]
  const service = top?.service ?? ""
  const sli = useLive<Sli>(
    ["sli", service],
    () => unwrap(api.GET("/sli/{service}", { params: { path: { service } } })),
    { enabled: Boolean(service) },
  )
  const detail = useLive(
    ["incident", top?.id ?? ""],
    () => unwrap(api.GET("/incidents/{incident_id}", { params: { path: { incident_id: top!.id } } })),
    { enabled: Boolean(top?.id) },
  )

  const attribution = detail.data?.attribution ?? null
  const kind = sli.data ? "measured" : "proposed"
  const brokenKind = detail.data?.history?.some(
    (h) => h.type === "cause_attributed" && h.decision_source === "ai_proposed",
  )
    ? "proposed"
    : "measured"
  const long = sli.data?.windows?.find((w) => w.window === "1h")
  const short = sli.data?.windows?.find((w) => w.window === "5m")
  const field = attribution?.fields?.[0]
  const commit = attribution?.change_event
  const handled = (detail.data?.history ?? []).filter((h) => HANDLED.test(h.type))
  const budgetTotal = top ? (top.error_budget_consumed ?? 0) + (top.error_budget_remaining ?? 0) : 0

  const header = (
    <PageHeader
      eyebrow="S1 Command center · /"
      title={<TwoVoice machine="What is burning, what is broken." human="What to do, what is handled." />}
      lead="Every number is computed from the stored run; every claim names its evidence."
      actions={<EvidenceLabel kind="measured" />}
    />
  )

  if (incidents.isLoading && !incidents.data) {
    return (
      <div className="m1-enter">
        {header}
        <div className="h-64 animate-pulse rounded-lg bg-surface-2" role="status" aria-busy aria-label="Loading incidents" />
      </div>
    )
  }

  if (incidents.isError && !incidents.data) {
    return (
      <div className="m1-enter">
        {header}
        <EmptyState title="The API is not reachable" next="Start the stack (make up-core) to view live incidents and burn rates." />
      </div>
    )
  }

  if (!rows.length || !top) {
    return (
      <div className="m1-enter">
        {header}
        <EmptyState title="Nothing user-visible is burning" next="Replay a scenario from Scenarios to see the chain run.">
          <Link href="/scenarios" className="inline-flex min-h-11 items-center rounded-md border border-line px-4 font-medium">Open Scenarios</Link>
        </EmptyState>
      </div>
    )
  }

  return (
    <div className="m1-enter min-w-0">
      {header}

      <div className="mb-6 grid gap-3 md:grid-cols-2">
        <Answer question="What is burning" kind={kind}>
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge level={top.severity as "SEV-1"} reason={top.severity_reason} />
            <span className="font-mono text-2xl font-semibold tabular-nums">
              {sli.data ? `${sli.data.single_window_burn.toFixed(0)}×` : "—"}
            </span>
            <Term id="burn-rate">burn</Term>
          </div>
          <p className="text-muted-foreground">{top.severity_reason}</p>
          <p className="font-mono text-xs text-muted-2">
            1h {long ? `${long.burn.toFixed(0)}× · ${pct(long.error_rate)}` : "—"} · 5m {short ? `${short.burn.toFixed(0)}× · ${pct(short.error_rate)}` : "—"} · SLI {sli.data ? pct(sli.data.sli) : "—"}
          </p>
        </Answer>

        <Answer question="What is broken" kind={brokenKind}>
          {detail.isLoading && !detail.data ? (
            <p className="text-muted-foreground">Loading attribution…</p>
          ) : attribution ? (
            <>
              <p className="font-mono">{attribution.object_kind}/{attribution.object_name}</p>
              {field ? <p className="break-words font-mono text-xs">{field.field}: {String(field.previous_value)} → {String(field.current_value)}</p> : null}
              {commit ? <p className="text-muted-foreground">commit <span className="font-mono">{commit.commit_sha ?? commit.id}</span> · {commit.message}</p> : null}
              <p className="text-muted-foreground">mechanism: <span className="font-mono">{attribution.mechanism}</span> · {attribution.support_text}</p>
            </>
          ) : (
            <p className="text-muted-foreground">
              {detail.data?.needs_review?.question ?? "Attribution declined or pending manual review — inspect the Attribution tab."}
            </p>
          )}
        </Answer>

        <Answer question="What to do next" kind={kind}>
          <p className="font-medium">{NEXT[top.status] ?? "On-call SRE: open the incident"}</p>
          <Link href={`/incidents/${top.id}?tab=plan`} className="inline-flex min-h-11 items-center text-brand underline-offset-4 hover:underline">Open the plan and guards</Link>
        </Answer>

        <Answer question="What is already handled" kind={kind}>
          {handled.length ? (
            <ul className="space-y-1">{handled.slice(0, 4).map((h) => <li key={h.seq}><span className="font-mono text-xs">{h.type}</span> — {h.note}</li>)}</ul>
          ) : (
            <p className="text-muted-foreground">No refusals, holds or escalations on this incident yet.</p>
          )}
          <p className="text-muted-foreground">{top.autonomy_level} · decision {top.decision_status.replaceAll("_", " ")}</p>
        </Answer>
      </div>

      <section aria-label="Incident queue" className="mb-6 min-w-0 rounded-lg border border-line bg-surface">
        <h2 className="dp-caps border-b border-line px-4 py-3 text-muted-2">Incident queue</h2>
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Incident queue table">
          <table className="w-full min-w-[760px] text-sm">
            <caption className="sr-only">Open incidents, newest run first</caption>
            <thead className="text-left text-muted-2">
              <tr className="border-b border-line">
                <th scope="col" className="px-3 py-2 font-medium" aria-sort={sort.key === "severity" ? (sort.dir === 1 ? "ascending" : "descending") : "none"}>
                  <button type="button" className="inline-flex min-h-8 items-center" onClick={() => setSort((s) => ({ key: "severity", dir: s.key === "severity" ? (s.dir === 1 ? -1 : 1) : 1 }))}>Severity</button>
                </th>
                <th scope="col" className="px-3 py-2 font-medium">State</th>
                <th scope="col" className="px-3 py-2 font-medium">Service</th>
                <th scope="col" className="px-3 py-2 font-medium">Summary</th>
                <th scope="col" className="px-3 py-2 font-medium" aria-sort={sort.key === "age" ? (sort.dir === 1 ? "ascending" : "descending") : "none"}>
                  <button type="button" className="inline-flex min-h-8 items-center" onClick={() => setSort((s) => ({ key: "age", dir: s.key === "age" ? (s.dir === 1 ? -1 : 1) : 1 }))}>Age</button>
                </th>
                <th scope="col" className="px-3 py-2 font-medium">Autonomy</th>
                <th scope="col" className="px-3 py-2 font-medium">Decision</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((inc) => (
                <tr key={inc.id} className="border-b border-line/60 last:border-0">
                  <td className="px-3 py-2"><SeverityBadge level={inc.severity as "SEV-1"} reason={inc.severity_reason} /></td>
                  <td className="px-3 py-2"><StateChip state={inc.status as IncidentState} /></td>
                  <td className="px-3 py-2 font-mono text-xs">{inc.service}</td>
                  <td className="px-3 py-2"><Link href={`/incidents/${inc.id}`} className="inline-flex min-h-11 items-center underline-offset-4 hover:underline">{inc.summary}</Link></td>
                  <td className="px-3 py-2 whitespace-nowrap">{inc.updated_at ? <><BstTime iso={inc.updated_at} className="text-xs" /> <span className="text-muted-2">({minutesAgo(inc.updated_at)}m)</span></> : "—"}</td>
                  <td className="px-3 py-2 font-mono">{inc.autonomy_level}</td>
                  <td className="px-3 py-2 text-xs text-muted-2">{inc.decision_status.replaceAll("_", " ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-label="Error budget" className="rounded-lg border border-line bg-surface p-4">
        <div className="mb-2 flex items-start justify-between gap-2">
          <h2 className="dp-caps text-muted-2">Error budget · {top.service}</h2>
          <EvidenceLabel kind={kind} />
        </div>
        <p className="font-mono text-2xl font-semibold tabular-nums">
          {pct(budgetTotal ? (top.error_budget_consumed ?? 0) / budgetTotal : 0)}
        </p>
        <p className="text-sm text-muted-foreground">
          consumed {num(top.error_budget_consumed)} of {num(budgetTotal)}; remaining {num(top.error_budget_remaining)}.
          {" "}Incidents that consumed it: <Link href={`/incidents/${top.id}`} className="underline-offset-4 hover:underline">{top.id}</Link>.
          {" "}The engineering manager reads this card.
        </p>
      </section>
    </div>
  )
}
