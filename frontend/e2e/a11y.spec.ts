import AxeBuilder from "@axe-core/playwright"
import { expect, test } from "@playwright/test"

const ROUTES = ["/", "/incidents/INC-A4F3XQ", "/incidents/INC-A4F3XQ?tab=plan", "/scenarios", "/scenarios?demo=1", "/adapters"]

for (const theme of ["dark", "light"] as const) {
  test.describe(`${theme} theme`, () => {
    test.use({ colorScheme: theme })

    test("no serious WCAG AA violations on S1, S2 tabs, S10 and adapters", async ({ page }) => {
      await page.addInitScript((t) => localStorage.setItem("theme", t), theme)
      for (const route of ROUTES) {
        await page.goto(route)
        await expect(page.locator("html")).toHaveAttribute("data-theme", theme)
        await expect(page.locator("main h1, main h2").first(), route).toBeVisible()
        const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa"]).analyze()
        expect(result.violations.map((v) => `${v.id} ${v.nodes[0]?.target.join(" ")}`), `${route} ${theme}`).toEqual([])
      }
    })
  })
}
