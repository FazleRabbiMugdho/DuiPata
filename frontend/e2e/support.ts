import fs from "node:fs"
import path from "node:path"
import type { Page, Route } from "@playwright/test"
import YAML from "yaml"

const mock = (n: string) => JSON.parse(fs.readFileSync(path.join(__dirname, "..", "src", "mocks", `${n}.json`), "utf-8"))
const CORS = { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*", "access-control-expose-headers": "*" }

export const sloYaml = fs.readFileSync(path.join(__dirname, "..", "..", "config", "slo.yaml"), "utf-8")

async function json(route: Route, body: unknown, status = 200) {
  if (route.request().method() === "OPTIONS") return route.fulfill({ status: 204, headers: CORS })
  return route.fulfill({ status, contentType: "application/json", headers: CORS, body: JSON.stringify(body) })
}

/** Stand-in for the Track 1 endpoints, built from the repo's own mocks and config. Records what the page asked for. */
export async function mockTrack1(page: Page, opts: { sli?: string; advanced?: boolean; health?: Record<string, unknown>; sources?: { name: string; status: string; since?: string }[] } = {}) {
  const calls: { url: string; method: string; body?: string }[] = []
  await page.route("http://localhost:8080/roles", (r) => json(r, []))
  await page.route("http://localhost:8080/sli/payments-api**", (r) => {
    const u = new URL(r.request().url())
    calls.push({ url: u.search, method: r.request().method() })
    const clean = u.searchParams.get("history_assumption") === "clean"
    const objective = u.searchParams.get("objective")
    const base = mock(opts.sli ?? (clean ? "sli_a_corrected_clean" : "sli_a_corrected_sustained"))
    if (objective === "0.99") {
      base.single_window_burn = 14.2
      base.windows = base.windows.map((w: { burn: number }) => ({ ...w, burn: 14.2 }))
      base.tiers = base.tiers.map((t: { factor: number }) => ({ ...t, long_burn: 14.2, short_burn: 14.2, fired: 14.2 >= t.factor }))
    }
    return json(r, base)
  })
  await page.route("http://localhost:8080/platform/health", (r) => json(r, { ...healthBase(), ...(opts.health ?? {}) }))
  await page.route("http://localhost:8080/sources", (r) => json(r, opts.sources ?? ["metrics", "logs", "traces", "changes"].map((name) => ({ name, status: "OK", gaps: [], detail: "fixture adapter" }))))
  await page.route("http://localhost:8080/sli/payments-api/advanced**", (r) => json(r, opts.advanced ? mock("advanced_i") : { available: false, run_id: "RUN-AAAAAAAA" }))
  await page.route("http://localhost:8080/telemetry/query", (r) => {
    const body = JSON.parse(r.request().postData() ?? "{}")
    calls.push({ url: "/telemetry/query", method: "POST", body: r.request().postData() ?? undefined })
    if (String(body.query).includes("nothing")) return json(r, { run_id: "RUN-AAAAAAAA", port: body.port, query_text: "sum(nothing{})[5m]", rows: [], count: 0, duration_ms: 1 })
    const ev = mock("evidence_set_a")
    const rows = body.port === "logs" ? ev.logs : body.port === "traces" ? ev.spans : ev.metrics
    return json(r, { run_id: "RUN-AAAAAAAA", port: body.port, query_text: `sum(${rows[0]?.name ?? "x"}{})[5m]`, rows, count: rows.length, duration_ms: 3 })
  })
  await page.route("http://localhost:8080/slo", (r) => {
    const req = r.request()
    calls.push({ url: "/slo", method: req.method(), body: req.postData() ?? undefined })
    if (req.method() === "PUT") return json(r, { snapshot_id: "CFG-SNAP-0123456789ab", slo_snapshot_id: "CFG-SNAP-aaaaaaaaaaaa", recomputed_incidents: ["INC-A4F3XQ"] })
    return json(r, { snapshot_id: "CFG-SNAP-c2b9ed5ae11b", slo_snapshot_id: "CFG-SNAP-bbbbbbbbbbbb", yaml: sloYaml, config: YAML.parse(sloYaml) })
  })
  return calls
}


const ago = (s: number) => new Date(Date.now() - s * 1000).toISOString()

export function healthBase(): Record<string, unknown> {
  const alert = (id: string, name: string, state: string, severity: string, condition: string, window: string, recovery: string, fired: string | null = null) => ({
    id, name, state, severity, condition, window, recovery, last_fired: fired, last_cleared: null, evidence: [`query:${id}`], value: null,
  })
  return {
    request_rate_per_min: 6000, latency_p95_ms: 18.4, own_slo: 0.9996, per_service_burn: { "payments-api": 142 }, budget_remaining: 254940, excluded_by_rule: { "canary-route": 0 }, sources: [], sample: false,
    services: [{ service: "payments-api", run_id: "RUN-AAAAAAAA", request_rate_per_min: 6000, user_visible_error_rate: 0.142, budget_remaining: 254940, burn: { "5m": 142, "1h": 142 }, excluded_by_rule: { "canary-route": 0, "mesh-local-rate-limit": 0, "retried-attempt": 0 } }],
    worker: { instance: "worker@duipata", heartbeat_age_s: 1.2, queue_depth: 0, oldest_age_s: null, done: 12, failed: 0, dead: 0, actions: { action_executed: 3, action_refused: 1, action_replayed: 0 } },
    own: { requests: 240, errors_5xx: 0, p50_ms: 6.1, p95_ms: 18.4, p99_ms: 31.0, method: "p50/p95 of DuiPata's own API requests, measured in the API process over its last 2,000 requests", objective: 0.99, slo_met: true },
    llm: { adapter: "llm", breaker: "closed", fallback: "rules" }, monitoring_blind: null,
    instances_seen: [{ instance: "api1", seen: ago(2), requests: 120, p95_ms: 17 }, { instance: "api2", seen: ago(3), requests: 120, p95_ms: 19 }],
    alerts: [
      alert("DuiPataBurnPage", "Fast burn, both windows", "firing", "page", "burn(1h) >= 14.4x AND burn(5m) >= 14.4x", "1h and 5m", "burn(5m) < 14.4x", ago(60)),
      alert("DuiPataWorkerStalled", "Worker stalled", "ok", "page", "worker heartbeat older than 15s OR oldest outbox row older than 60s, for 30s", "30s", "heartbeat age < 15s AND queue age < 60s"),
      alert("DuiPataSelfHealRevert", "Self-heal reverted a change", "ok", "ticket", "a self_heal_reverted event in the last 5 minutes", "5m", "no revert for 5 minutes"),
      alert("DuiPataWatchdog", "Dead-man's switch", "firing", "none", "always firing (vector(1))", "always", "never clears", ago(600)),
    ],
  }
}
