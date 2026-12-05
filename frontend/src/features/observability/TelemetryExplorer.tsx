"use client"

import { useQuery } from "@tanstack/react-query"
import { useSearchParams } from "next/navigation"
import { Suspense, useCallback, useEffect, useRef, useState } from "react"
import { BstTime } from "@/components/domain/BstTime"
import { EmptyState } from "@/components/domain/EmptyState"
import { EvidenceLabel } from "@/components/domain/EvidenceLabel"
import { flashEvidence } from "@/components/domain/EvidenceChip"
import { Ground } from "@/components/domain/Ground"
import { KitIcon } from "@/components/domain/KitIcon"
import { PageHeader } from "@/components/domain/PageHeader"
import { TwoVoice } from "@/components/domain/Voice"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { api, ApiError, unwrap } from "@/lib/api/client"
import { cn } from "@/lib/utils"
import { Segmented } from "./Segmented"

type Port = "metrics" | "logs" | "traces"
type Row = Record<string, unknown> & { id: string }
type Result = { run_id: string; port: Port; query_text: string; rows: Row[]; count: number; duration_ms: number }
type LogEntry = { port: Port; query: string; count: number; ms: number; ok: boolean }

const EXAMPLE: Record<Port, string> = {
  metrics: "name=envoy_cluster_upstream_rq_pending_overflow",
  logs: "response_flags=UO",
  traces: "kind=CLIENT",
}

function Explorer() {
  const params = useSearchParams()
  const [port, setPort] = useState<Port>((params.get("port") as Port) || "metrics")
  // each port keeps its own query and result, so switching tabs and back restores what you had
  const [queries, setQueries] = useState<Record<Port, string>>(() => ({ metrics: "", logs: "", traces: "", [(params.get("port") as Port) || "metrics"]: params.get("q") ?? "" }))
  const query = queries[port]
  const setQuery = (v: string) => setQueries((o) => ({ ...o, [port]: v }))
  const [runId, setRunId] = useState(params.get("run") ?? "")
  const [results, setResults] = useState<Partial<Record<Port, Result>>>({})
  const result = results[port] ?? null
  const setResult = (res: Result) => setResults((o) => ({ ...o, [res.port]: res }))
  const [error, setError] = useState<string | null>(null)
  const [log, setLog] = useState<LogEntry[]>([])
  const [busy, setBusy] = useState(false)
  const flash = params.get("flash")
  const ran = useRef(false)

  const sources = useQuery({
    queryKey: ["sources"], retry: false, refetchInterval: 5000,
    queryFn: async () => (await unwrap(api.GET("/sources"))).data,
  })

  const run = useCallback(async (p: Port, q: string, r: string) => {
    setBusy(true)
    setError(null)
    try {
      const { data } = await unwrap(api.POST("/telemetry/query", { body: { port: p, query: q, run_id: r || null } }))
      const res = data as unknown as Result
      setResult(res)
      setLog((l) => [{ port: p, query: res.query_text, count: res.count, ms: res.duration_ms, ok: true }, ...l].slice(0, 20))
    } catch (e) {
      const msg = e instanceof ApiError ? `${e.error}: ${e.message}` : "The API is not reachable"
      setError(msg)
      setLog((l) => [{ port: p, query: q, count: 0, ms: 0, ok: false }, ...l].slice(0, 20))
    } finally {
      setBusy(false)
    }
  }, [])

  useEffect(() => {
    if (ran.current || !params.get("q")) return
    ran.current = true
    void run(port, query, runId)
  }, [params, port, query, runId, run])

  useEffect(() => {
    if (result && flash) window.setTimeout(() => flashEvidence(flash), 120)
  }, [result, flash])

  return (
    <div className="m1-enter">
      <Ground name="keyline" />
      <PageHeader
        eyebrow="Telemetry explorer · /telemetry"
        title={<TwoVoice machine="Every query is logged." human="Every gap is named." />}
        lead="Run any query the platform ran. Paste the text from an evidence link and you get the same rows."
      />
      <ul className="mb-4 flex flex-wrap gap-2" aria-label="Source status">
        {(sources.data ?? []).map((s) => (
          <li key={s.name} className={cn("inline-flex items-center gap-1.5 rounded-sm border px-2 py-1 font-mono text-xs", s.status === "OK" ? "border-line-strong" : "border-sev-2 text-sev-2")}>
            <KitIcon name={s.status === "OK" ? "dp-resolved" : "dp-degraded"} size={16} />{s.name}: {s.status}
          </li>
        ))}
        {sources.isError ? <li className="font-mono text-xs text-sev-2">sources unavailable</li> : null}
      </ul>
      <form className="mb-5 grid gap-3 rounded-lg border border-line bg-surface p-4 lg:grid-cols-[auto_1fr_14rem_auto] lg:items-end" onSubmit={(e) => { e.preventDefault(); void run(port, query, runId) }}>
        <div className="space-y-1.5"><Label>Port</Label><div><Segmented label="Port" value={port} onChange={(v) => { setPort(v); setError(null); setQueries((o) => (o[v] ? o : { ...o, [v]: EXAMPLE[v] })) }} options={[{ value: "metrics", label: "Metrics" }, { value: "logs", label: "Logs" }, { value: "traces", label: "Traces" }]} /></div></div>
        <div className="space-y-1.5"><Label htmlFor="q">Query</Label><Input id="q" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={EXAMPLE[port]} className="h-11 font-mono" /></div>
        <div className="space-y-1.5"><Label htmlFor="run">Run (blank = latest)</Label><Input id="run" value={runId} onChange={(e) => setRunId(e.target.value)} placeholder="RUN-…" className="h-11 font-mono" /></div>
        <button type="submit" disabled={busy || !query.trim()} className="min-h-11 rounded-md bg-primary px-5 text-sm font-semibold text-primary-foreground disabled:opacity-50">{busy ? "Running…" : "Run query"}</button>
      </form>

      {error ? <p role="alert" className="mb-4 rounded-md border border-sev-1 bg-sev-1-bg p-3 text-sm text-ink">{error}</p> : null}

      <div className="grid gap-5 xl:grid-cols-[1fr_22rem]">
        <section aria-labelledby="res-title" className={`dp-card dp-wm-corner-leaf dp-scan min-w-0 ${result ? "run" : ""}`}>
          <header className="mb-3 flex flex-wrap items-center justify-between gap-2"><h2 id="res-title" className="text-base font-semibold">Results</h2><EvidenceLabel kind="measured" /></header>
          {!result ? (
            <EmptyState title="Nothing run yet" next={`Try ${EXAMPLE[port]} after replaying a scenario.`} className="border-0 py-6" />
          ) : (
            <>
              <p className="mb-2 break-all font-mono text-xs text-muted-foreground" data-testid="query-text">{result.query_text} · {result.count} rows · {result.duration_ms} ms · {result.run_id}</p>
              {result.count === 0 ? <p className="rounded-md border border-dashed border-line-strong p-3 text-sm">No rows. That is a finding, not a zero: the signal may not exist in this run.</p> : (
                <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Query results, scrollable"><table className="w-full min-w-[32rem] text-left text-sm"><caption className="sr-only">Query results</caption>
                  <thead><tr className="text-xs text-muted-2">{HEAD[result.port].map((h) => <th key={h} className="py-2 pr-3 font-medium">{h}</th>)}</tr></thead>
                  <tbody>{result.rows.map((r) => <tr key={r.id} data-evidence-id={r.id} className="border-t border-line align-top">{cells(result.port, r)}</tr>)}</tbody>
                </table></div>
              )}
            </>
          )}
        </section>
        <aside className="space-y-5">
          <section aria-labelledby="ql-title" className="dp-card dp-steep-in">
            <h2 id="ql-title" className="mb-2 text-base font-semibold">Query log</h2>
            {log.length === 0 ? <p className="text-sm text-muted-foreground">Queries you run appear here with their row counts.</p> : (
              <ol className="space-y-2">{log.map((l, i) => (
                <li key={i} className={cn("rounded-md border p-2 font-mono text-xs", l.ok ? "border-line" : "border-sev-1")}>
                  <span className="mr-1 inline-flex align-middle"><KitIcon name={l.port === "metrics" ? "dp-metric" : l.port === "logs" ? "dp-log" : "dp-span"} size={16} /></span>
                  {l.query}<br /><span className="text-muted-2">{l.ok ? `${l.count} rows, ${l.ms} ms` : "failed"}</span>
                </li>))}
              </ol>
            )}
          </section>
          <section aria-labelledby="gap-title" className="dp-card dp-card--human dp-steep-in">
            <h2 id="gap-title" className="mb-2 text-base font-semibold">Gaps</h2>
            <ul className="space-y-2 text-sm">
              {result && result.count === 0 ? <li className="rounded-md bg-surface-2 p-2 text-muted-foreground"><KitIcon name="dp-no-data" size={16} className="mr-1 inline" />No rows for this query. Absence is not zero.</li> : null}
              <li className="rounded-md bg-surface-2 p-2 text-muted-foreground"><KitIcon name="dp-gap" size={16} className="mr-1 inline" />Gaps found while correlating an incident are listed in its evidence event: orphan CLIENT spans, logs without spans, absent counters.</li>
            </ul>
          </section>
        </aside>
      </div>
    </div>
  )
}

const HEAD: Record<Port, string[]> = { metrics: ["id", "name", "labels", "value"], logs: ["id", "time", "service", "message"], traces: ["id", "trace", "kind", "status", "service"] }

function cells(port: Port, r: Row) {
  const id = <td className="py-2 pr-3 font-mono text-xs">{r.id}</td>
  if (port === "metrics") {
    const pts = (r.points as { value: number | null }[]) ?? []
    const last = pts.at(-1)?.value
    return <>{id}<td className="py-2 pr-3 font-mono text-xs">{String(r.name)}</td><td className="py-2 pr-3 font-mono text-xs break-all">{JSON.stringify(r.labels)}</td><td className="num py-2 pr-3">{last == null ? "no data" : last.toLocaleString("en-US")}</td></>
  }
  if (port === "logs") return <>{id}<td className="py-2 pr-3"><BstTime iso={String(r.timestamp)} className="text-xs" /></td><td className="py-2 pr-3 font-mono text-xs">{String(r.service)}</td><td className="py-2 pr-3 text-xs break-all">{String(r.message)}</td></>
  return <>{id}<td className="py-2 pr-3 font-mono text-xs">{String(r.trace_id)}</td><td className="py-2 pr-3 font-mono text-xs">{String(r.kind)}</td><td className="py-2 pr-3 font-mono text-xs">{String(r.status)}</td><td className="py-2 pr-3 font-mono text-xs">{String(r.service)}</td></>
}

export function TelemetryExplorer() {
  return <Suspense fallback={<div className="h-64 animate-pulse rounded-lg bg-surface-2" role="status" aria-busy />}><Explorer /></Suspense>
}
