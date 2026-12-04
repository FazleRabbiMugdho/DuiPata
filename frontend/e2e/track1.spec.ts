import AxeBuilder from "@axe-core/playwright"
import { expect, test } from "@playwright/test"
import { mockTrack1 } from "./support"

test.describe("S3 SLI and exclusions", () => {
  test("shows the waterfall, the two-window ladder, the budget and the paths", async ({ page }) => {
    await mockTrack1(page, { sli: "sli_b_corrected" })
    await page.goto("/sli/payments-api")
    await expect(page.getByRole("heading", { name: "What users saw, not what the dashboard said" })).toBeVisible()
    await expect(page.getByText("Dashboard (raw, nothing excluded)")).toBeVisible()
    await expect(page.getByText("14.20%").first()).toBeVisible() // 4,260 / 30,000, rebuilt from sli_without
    await expect(page.getByText("removed 4,242 requests: rollout = canary")).toBeVisible()
    await expect(page.getByText("SLI without this rule")).toBeVisible()
    await expect(page.getByRole("heading", { name: "Two windows must agree" })).toBeVisible()
    await expect(page.getByText("not used to page")).toBeVisible()
    await expect(page.getByTestId("served-by")).toContainText("request path")
    await expect(page.getByTestId("path-agreement")).toContainText("paths agree")
    await expect(page.getByText("measured").first()).toBeVisible()
  })

  test("scenario A: 142×, four tiers fired, 1.64% of the budget", async ({ page }) => {
    await mockTrack1(page)
    await page.goto("/sli/payments-api")
    await expect(page.getByText("142.0×").first()).toBeVisible()
    await expect(page.getByText("1.64%")).toBeVisible()
    await expect(page.locator("[data-fired=true]")).toHaveCount(4)
    await expect(page.getByText("ticket", { exact: true }).first()).toBeVisible()
  })

  test("the history toggle refetches with the clean assumption", async ({ page }) => {
    const calls = await mockTrack1(page)
    await page.goto("/sli/payments-api")
    await page.getByRole("radio", { name: /Clean/ }).click()
    await expect.poll(() => calls.some((c) => c.url.includes("history_assumption=clean"))).toBe(true)
    await expect(page.getByText("11.8×").first()).toBeVisible()
  })

  test("a missing run is a designed empty state, not an error page", async ({ page }) => {
    await page.route("http://localhost:8080/sli/payments-api**", (r) => r.fulfill({ status: 404, contentType: "application/json", headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" }, body: JSON.stringify({ error: "NOT_FOUND", message: "no run has been replayed yet", detail: {} }) }))
    await page.goto("/sli/payments-api")
    await expect(page.getByRole("heading", { name: "No SLI to show yet" })).toBeVisible()
  })

  for (const vp of [{ width: 360, height: 800 }, { width: 1440, height: 900 }]) {
    for (const theme of ["dark", "light"] as const) {
      test(`${vp.width}px ${theme}: AA, no overflow`, async ({ page }) => {
        await page.setViewportSize(vp)
        await page.addInitScript((t) => localStorage.setItem("theme", t), theme)
        await mockTrack1(page, { sli: "sli_b_corrected" })
        await page.goto("/sli/payments-api")
        await expect(page.getByTestId("served-by")).toBeVisible()
        await page.waitForTimeout(700) // M19/M20 settle
        expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
        const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze()
        expect(res.violations.map((v) => `${v.id} ${v.nodes[0]?.target.join(" ")}`)).toEqual([])
      })
    }
  }
})

test.describe("S8 SLO config", () => {
  test("only platform-engineer can save; others see why", async ({ page }) => {
    await mockTrack1(page)
    await page.goto("/slo")
    await expect(page.getByTestId("needs-role")).toContainText("requires platform-engineer")
    await expect(page.getByRole("button", { name: "Save as new snapshot" })).toBeDisabled()
  })

  test("0.99 previews 14.2× live, then saves a new snapshot with a toast", async ({ page }) => {
    const calls = await mockTrack1(page)
    await page.addInitScript(() => localStorage.setItem("duipata-session", JSON.stringify({ state: { role: "platform-engineer", actor: "platform-demo" }, version: 0 })))
    await page.goto("/slo")
    const obj = page.getByLabel("Objective for payments-api")
    await expect(obj).toHaveValue("0.999")
    await obj.fill("0.99")
    await expect.poll(() => calls.some((c) => c.url.includes("objective=0.99"))).toBe(true)
    await expect(page.locator("td[data-changed=true]").first()).toBeVisible()
    await page.getByRole("button", { name: "Save as new snapshot" }).click()
    await expect(page.getByText("Saved. Config snapshot CFG-SNAP-0123456789ab")).toBeVisible()
    const put = calls.find((c) => c.method === "PUT")!
    const yamlText = JSON.parse(put.body!).yaml as string
    expect(yamlText).toContain("objective: 0.99")
    expect(yamlText).toContain("burn_rate_ladder")
  })

  test("an exclusion can be switched off and is included in the saved document", async ({ page }) => {
    const calls = await mockTrack1(page)
    await page.addInitScript(() => localStorage.setItem("duipata-session", JSON.stringify({ state: { role: "platform-engineer", actor: "platform-demo" }, version: 0 })))
    await page.goto("/slo")
    await page.getByRole("switch", { name: "canary-route enabled" }).click()
    await page.getByRole("button", { name: "Save as new snapshot" }).click()
    await expect.poll(() => JSON.parse(calls.find((c) => c.method === "PUT")?.body ?? '{"yaml":""}').yaml as string).toMatch(/id: canary-route\s+enabled: false/)
  })

  for (const vp of [{ width: 360, height: 800 }, { width: 1440, height: 900 }]) {
    for (const theme of ["dark", "light"] as const) {
      test(`${vp.width}px ${theme}: AA, no overflow`, async ({ page }) => {
        await page.setViewportSize(vp)
        await page.addInitScript((t) => localStorage.setItem("theme", t), theme)
        await mockTrack1(page)
        await page.goto("/slo")
        await expect(page.getByLabel("Objective for payments-api")).toBeVisible()
        expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
        const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze()
        expect(res.violations.map((v) => `${v.id} ${v.nodes[0]?.target.join(" ")}`)).toEqual([])
      })
    }
  }
})

test.describe("Telemetry explorer", () => {
  test("runs a query, shows rows with mono ids, logs the query and the source strip", async ({ page }) => {
    const calls = await mockTrack1(page)
    await page.goto("/telemetry")
    await expect(page.getByLabel("Source status").getByText("metrics: OK")).toBeVisible()
    await page.getByRole("textbox", { name: "Query" }).fill("name=envoy_cluster_upstream_cx_overflow")
    await page.getByRole("button", { name: "Run query" }).click()
    await expect(page.getByTestId("query-text")).toContainText("rows")
    await expect(page.locator("tbody tr").first()).toBeVisible()
    await expect(page.getByRole("heading", { name: "Query log" })).toBeVisible()
    await expect(page.locator("ol li").first()).toContainText("rows")
    expect(JSON.parse(calls.find((c) => c.url === "/telemetry/query")!.body!).port).toBe("metrics")
  })

  test("an evidence link opens with its exact query and flashes the matched row", async ({ page }) => {
    await mockTrack1(page)
    await page.goto("/telemetry?port=metrics&q=name%3Denvoy_cluster_upstream_cx_overflow&flash=MET-A3")
    await expect(page.getByTestId("query-text")).toBeVisible()
    await expect(page.locator("[data-evidence-id=MET-A3]")).toBeVisible()
    await expect(page.locator("[data-evidence-id=MET-A3]")).toHaveClass(/m23-flash/)
  })

  test("no rows is shown as a finding, not a zero", async ({ page }) => {
    await mockTrack1(page)
    await page.goto("/telemetry?port=metrics&q=name%3Dnothing")
    await expect(page.getByText("That is a finding, not a zero", { exact: false })).toBeVisible()
    await expect(page.getByText("Absence is not zero")).toBeVisible()
  })

  test("an API failure is an alert with the error code", async ({ page }) => {
    await page.route("http://localhost:8080/**", (r) => r.request().method() === "OPTIONS" ? r.fulfill({ status: 204, headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*", "access-control-allow-methods": "*" } }) : r.fulfill({ status: 404, contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: JSON.stringify({ error: "NOT_FOUND", message: "no run has been replayed yet", detail: {} }) }))
    await page.goto("/telemetry?port=logs&q=response_flags%3DUO")
    await expect(page.locator("p[role=alert]")).toContainText("NOT_FOUND")
  })

  for (const theme of ["dark", "light"] as const) {
    test(`360px ${theme}: AA, no overflow`, async ({ page }) => {
      await page.setViewportSize({ width: 360, height: 800 })
      await page.addInitScript((t) => localStorage.setItem("theme", t), theme)
      await mockTrack1(page)
      await page.goto("/telemetry?port=logs&q=response_flags%3DUO")
      await expect(page.getByTestId("query-text")).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
      const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze()
      expect(res.violations.map((v) => `${v.id} ${v.nodes[0]?.target.join(" ")}`)).toEqual([])
    })
  }
})

test("S3 shows both SLI paths and says they agree", async ({ page }) => {
  await mockTrack1(page)
  await page.goto("/sli/payments-api")
  await expect(page.getByRole("heading", { name: "Two SLI paths" })).toBeVisible()
  await expect(page.getByTestId("paths-verdict")).toContainText("They agree")
  await expect(page.getByText("request path (rows)")).toBeVisible()
  await expect(page.getByText("metric path (series)")).toBeVisible()
})

test.describe("S3 for a 72 h run (Part II)", () => {
  test("sparkline hatches the scrape gap, marks the reset, and never draws zero", async ({ page }) => {
    await mockTrack1(page, { advanced: true })
    await page.goto("/sli/payments-api")
    await expect(page.getByTestId("advanced-panel")).toBeVisible()
    await expect(page.getByTestId("spark-gap").first()).toContainText("no data")
    await expect(page.getByTestId("spark-reset").first()).toContainText("counter reset")
    await expect(page.getByTestId("join-note")).toContainText("[A]")
  })

  test("latency is its own indicator with its own windows", async ({ page }) => {
    await mockTrack1(page, { advanced: true })
    await page.goto("/sli/payments-api")
    await page.getByRole("radio", { name: /Latency/ }).click()
    await expect(page.getByRole("list", { name: "Latency burn per window" })).toBeVisible()
    await expect(page.getByText("slower than 300 ms").first()).toBeVisible()
  })

  test("a merchant breaches inside a healthy aggregate and the low-traffic route cannot page", async ({ page }) => {
    await mockTrack1(page, { advanced: true })
    await page.goto("/sli/payments-api")
    await expect(page.locator("tr[data-breach=true]").first()).toContainText("M-1007")
    const payout = page.locator("tr[data-low-traffic=true]")
    await expect(payout).toContainText("/v1/payments/payout")
    await expect(payout).toContainText("low traffic")
    await expect(payout).toContainText("cannot page")
  })

  test("the export buttons ask for the OpenSLO and Prometheus files", async ({ page }) => {
    await mockTrack1(page, { advanced: true })
    const asked: string[] = []
    await page.route("http://localhost:8080/export/**", (r) => { asked.push(new URL(r.request().url()).pathname); return r.request().method() === "OPTIONS" ? r.fulfill({ status: 204, headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" } }) : r.fulfill({ status: 200, contentType: "application/yaml", headers: { "access-control-allow-origin": "*" }, body: "apiVersion: openslo/v1\n" }) })
    await page.goto("/sli/payments-api")
    await page.getByRole("button", { name: "OpenSLO" }).click()
    await page.getByRole("button", { name: "Prometheus rules" }).click()
    await expect.poll(() => asked.join()).toContain("/export/openslo/payments-api")
    await expect.poll(() => asked.join()).toContain("/export/prometheus-rules/payments-api")
  })

  for (const vp of [{ width: 360, height: 800 }, { width: 1440, height: 900 }]) {
    for (const theme of ["dark", "light"] as const) {
      test(`${vp.width}px ${theme}: AA, no overflow`, async ({ page }) => {
        await page.setViewportSize(vp)
        await page.addInitScript((t) => localStorage.setItem("theme", t), theme)
        await mockTrack1(page, { advanced: true })
        await page.goto("/sli/payments-api")
        await expect(page.getByTestId("advanced-panel")).toBeVisible()
        await page.waitForTimeout(700)
        expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
        const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze()
        expect(res.violations.map((v) => `${v.id} ${v.nodes[0]?.target.join(" ")}`)).toEqual([])
      })
    }
  }
})

test.describe("R7 banner", () => {
  test("a down Collector shows the M28 banner with the BST time and says analysis continues", async ({ page }) => {
    await mockTrack1(page, { sources: [{ name: "metrics", status: "OK" }, { name: "collector", status: "DOWN", since: "2026-12-02T20:31:10Z" }] })
    await page.goto("/")
    const banner = page.getByRole("status").filter({ hasText: "collector down since 02:31:10 BST" })
    await expect(banner).toBeVisible()
    await expect(banner).toContainText("Analysis continues")
    await expect(banner).toContainText("labelled")
  })

  test("no banner while every source is OK", async ({ page }) => {
    await mockTrack1(page)
    await page.goto("/")
    await expect(page.getByText("A telemetry source is degraded")).toHaveCount(0)
  })
})

test.describe("S9 platform health", () => {
  test("tiles, excluded-per-rule, worker, instances, alerts and the own-SLO and latency cards", async ({ page }) => {
    await mockTrack1(page)
    await page.goto("/health")
    await expect(page.getByRole("region", { name: "Request rate" })).toContainText("6,000/min")
    await expect(page.getByRole("region", { name: "User-visible error rate" })).toContainText("14.20%")
    await expect(page.getByRole("region", { name: "Burn 5m" })).toContainText("142.0×")
    await expect(page.getByRole("region", { name: "Budget remaining" })).toContainText("254,940")
    await expect(page.getByRole("table", { name: "Requests removed from the SLI by each exclusion rule" })).toContainText("canary-route")
    await expect(page.getByText("Heartbeat age", { exact: true })).toBeVisible()
    await expect(page.getByText("api1").first()).toBeVisible()
    await expect(page.getByTestId("own-slo")).toContainText("99.96%")
    await expect(page.getByTestId("latency-card")).toContainText("18.4 ms p95")
    await expect(page.getByTestId("latency-card")).toContainText("Method.")
  })

  test("every alert states its condition, window and recovery; the watchdog says always firing", async ({ page }) => {
    await mockTrack1(page)
    await page.goto("/health")
    const rows = page.locator("[data-alert]")
    await expect(rows).toHaveCount(4)
    await expect(page.locator("[data-alert=DuiPataBurnPage]")).toHaveAttribute("data-state", "firing")
    await expect(page.locator("[data-alert=DuiPataBurnPage]")).toContainText("burn(1h) >= 14.4x AND burn(5m) >= 14.4x")
    await expect(page.locator("[data-alert=DuiPataBurnPage]")).toContainText("burn(5m) < 14.4x")
    await expect(page.locator("[data-alert=DuiPataWorkerStalled]")).toContainText("heartbeat age < 15s")
    await expect(page.locator("[data-alert=DuiPataWatchdog]")).toContainText("always firing")
    await expect(page.locator("[data-alert=DuiPataSelfHealRevert]")).toContainText("never")
    await expect(page.getByRole("link", { name: "Evidence query" }).first()).toHaveAttribute("href", /\/telemetry\?port=metrics&q=/)
  })

  test("a stale heartbeat reads as a problem, and a blind monitor gets its own state", async ({ page }) => {
    await mockTrack1(page, { health: { worker: { instance: "w", heartbeat_age_s: 61, queue_depth: 4, oldest_age_s: 75, done: 1, failed: 0, dead: 0, actions: {} }, monitoring_blind: { since: new Date().toISOString(), reason: "Prometheus unreachable" } } })
    await page.goto("/health")
    await expect(page.getByTestId("blind")).toContainText("Monitoring is blind")
    await expect(page.getByTestId("blind").getByRole("status")).toContainText("Prometheus unreachable")
    await expect(page.getByText("61 s")).toBeVisible()
  })

  test("an unreachable API is a designed empty state", async ({ page }) => {
    await page.route("http://localhost:8080/**", (r) => r.request().method() === "OPTIONS" ? r.fulfill({ status: 204, headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" } }) : r.abort())
    await page.goto("/health")
    await expect(page.getByRole("heading", { name: "The API is not reachable" })).toBeVisible()
  })

  for (const vp of [{ width: 360, height: 800 }, { width: 1440, height: 900 }]) {
    for (const theme of ["dark", "light"] as const) {
      test(`${vp.width}px ${theme}: AA, no overflow`, async ({ page }) => {
        await page.setViewportSize(vp)
        await page.addInitScript((t) => localStorage.setItem("theme", t), theme)
        await mockTrack1(page)
        await page.goto("/health")
        await expect(page.locator("[data-alert]").first()).toBeVisible()
        expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
        const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze()
        expect(res.violations.map((v) => `${v.id} ${v.nodes[0]?.target.join(" ")}`)).toEqual([])
      })
    }
  }
})
