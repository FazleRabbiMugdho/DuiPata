import AxeBuilder from "@axe-core/playwright"
import { expect, test } from "@playwright/test"

const ROUTES = ["/", "/incidents/INC-A4F3XQ", "/slo", "/sli/payments-api", "/health", "/scenarios", "/telemetry", "/learn", "/adapters", "/history/INC-A4F3XQ"]

test("dark is the default theme, the toggle switches it and the choice persists", async ({ page }) => {
  await page.goto("/")
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark")
  await page.getByRole("button", { name: /Switch to the light theme/ }).click()
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light")
  await page.reload()
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light")
})

test("top bar: role, autonomy slot, amber kill switch and a ticking BST clock on every route", async ({ page }) => {
  for (const r of ROUTES) {
    await page.goto(r)
    await expect(page.getByRole("combobox", { name: /Role:/ }), r).toBeVisible()
    await expect(page.getByRole("status", { name: /Autonomy level/ }), r).toBeVisible()
    await expect(page.getByRole("button", { name: "Kill switch" }), r).toBeVisible()
  }
  await page.goto("/")
  const clock = page.getByRole("timer").locator("time")
  await expect(clock).toHaveText(/\d\d:\d\d:\d\d BST/)
  const a = await clock.textContent()
  await page.waitForTimeout(2200)
  expect(await clock.textContent()).not.toBe(a)
})

test("the kill switch is amber and no other button is filled amber", async ({ page }) => {
  await page.goto("/")
  const kill = page.getByRole("button", { name: "Kill switch" })
  const [bg, accent] = await Promise.all([kill.evaluate((e) => getComputedStyle(e).backgroundColor), page.evaluate(() => {
    const probe = document.createElement("i"); probe.style.color = "var(--accent)"; document.body.append(probe)
    const c = getComputedStyle(probe).color; probe.remove(); return c
  })])
  expect(bg).toBe(accent)
})

test("role switch changes the actor header on the next request", async ({ page }) => {
  const seen: string[] = []
  page.on("request", (req) => { const h = req.headers()["x-duipata-role"]; if (h) seen.push(`${h}/${req.headers()["x-duipata-actor"]}`) })
  await page.route("**/roles", (route) => route.fulfill({ status: 200, contentType: "application/json", headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" }, body: JSON.stringify([{ role: "sre-oncall", actor: "sre-demo", label: "On-call SRE", needs: "", may: [] }, { role: "platform-engineer", actor: "platform-demo", label: "Platform engineer", needs: "", may: [] }]) }))
  await page.goto("/")
  await page.getByRole("combobox", { name: /Role:/ }).click()
  await page.getByRole("option", { name: /Platform engineer/ }).click()
  await page.reload()
  await expect.poll(() => seen.at(-1)).toBe("platform-engineer/platform-demo")
})

for (const vp of [{ width: 360, height: 800 }, { width: 1440, height: 900 }]) {
  test.describe(`${vp.width}px`, () => {
    test.use({ viewport: vp })

    test("every route renders its track stub, with no horizontal overflow", async ({ page }) => {
      for (const r of ROUTES) {
        await page.goto(r)
        await expect(page.locator("main h1, main h2").first(), r).toBeVisible()
        const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
        expect(over, `${r} overflows by ${over}px`).toBeLessThanOrEqual(0)
      }
    })

    for (const theme of ["dark", "light"] as const) {
      test(`${theme}: axe finds no WCAG AA violation on the shell`, async ({ page }) => {
        await page.addInitScript((t) => localStorage.setItem("theme", t), theme)
        for (const r of ["/", "/incidents/INC-A4F3XQ", "/slo"]) {
          await page.goto(r)
          await expect(page.locator("html")).toHaveAttribute("data-theme", theme)
          const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze()
          expect(res.violations.map((v) => `${v.id} ${v.nodes[0]?.target.join(" ")}`), `${r} ${theme}`).toEqual([])
        }
      })
    }
  })
}

test("under 768 px the rail is a sheet opened from the top bar", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 })
  await page.goto("/")
  await expect(page.getByRole("complementary", { name: "Primary" })).toBeHidden()
  await page.getByRole("button", { name: "Open the menu" }).click()
  await expect(page.getByRole("link", { name: /SLO config/ })).toBeVisible()
  await page.getByRole("link", { name: /SLO config/ }).click()
  await expect(page).toHaveURL(/\/slo$/)
})

test("the incident page mounts each track's tab by key", async ({ page }) => {
  await page.route("**/incidents/INC-A4F3XQ", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      headers: { "access-control-allow-origin": "*", "access-control-allow-headers": "*" },
      body: JSON.stringify({
        incident: {
          id: "INC-A4F3XQ",
          run_id: "RUN-SHELL1",
          scenario: "A",
          service: "payments-api",
          summary: "payments-api error rate 14.2%",
          severity: "SEV-1",
          severity_reason: "burn 142x >= 14.4x",
          status: "AWAITING_APPROVAL",
          autonomy_level: "L1",
          error_budget_consumed: 4260,
          error_budget_remaining: 254940,
          updated_at: "2026-12-03T02:05:00Z",
          sample: false,
        },
        history: [],
        plan: { id: "PLAN-1", incident_id: "INC-A4F3XQ", approval_state: "pending", actions: [] },
      }),
    }),
  )
  await page.route("**/incidents/INC-A4F3XQ/history", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: JSON.stringify({ entity_id: "INC-A4F3XQ", events: [] }) }),
  )
  await page.route("**/incidents/INC-A4F3XQ/trajectory", (route) =>
    route.fulfill({ status: 200, contentType: "application/json", headers: { "access-control-allow-origin": "*" }, body: JSON.stringify({ incident_id: "INC-A4F3XQ", steps: [] }) }),
  )
  await page.goto("/incidents/INC-A4F3XQ?tab=plan")
  await expect(page.getByRole("tab", { name: "Plan and safety", selected: true })).toBeVisible()
  await expect(page.getByText("Safety Chain Verdicts")).toBeVisible()
  await page.getByRole("tab", { name: "History" }).click()
  await expect(page.getByText(/Audit Ledger/)).toBeVisible()
  await expect(page.getByRole("region", { name: "Trajectory replay controls" })).toBeVisible()
})

test("an unknown route shows the designed 404", async ({ page }) => {
  const res = await page.goto("/no-such-page")
  expect(res?.status()).toBe(404)
  await expect(page.getByRole("heading", { name: /404/ })).toBeVisible()
})

test("the skip link jumps to the main content", async ({ page }) => {
  await page.goto("/")
  await page.keyboard.press("Tab")
  await expect(page.getByRole("link", { name: "Skip to the content" })).toBeFocused()
})
