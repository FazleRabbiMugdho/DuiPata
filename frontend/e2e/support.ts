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
export async function mockTrack1(page: Page, opts: { sli?: string; advanced?: boolean; sources?: { name: string; status: string; since?: string }[] } = {}) {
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
