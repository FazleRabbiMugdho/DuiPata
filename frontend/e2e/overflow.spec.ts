import { expect, test } from "@playwright/test"

const ROUTES = [
  "/", "/incidents/INC-A4F3XQ", "/incidents/INC-A4F3XQ?tab=plan", "/scenarios", "/scenarios?demo=1",
  "/adapters", "/slo", "/sli/payments-api", "/health", "/telemetry", "/learn", "/history/INC-A4F3XQ",
]

test("every route stays inside 360 px and 1440 px with no horizontal scroll", async ({ page }) => {
  for (const route of ROUTES) {
    await page.goto(route)
    await expect(page.locator("main h1, main h2").first(), route).toBeVisible()
    const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(over, `${route} overflows by ${over}px`).toBeLessThanOrEqual(0)
  }
})
