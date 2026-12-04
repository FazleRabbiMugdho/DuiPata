import { expect, test } from "@playwright/test"
import { LIVE, SKIP, replay } from "./live"

test.describe("Refusals", () => {
  test.skip(!LIVE, SKIP)

  test("F: rollback proposed, not executed", async ({ page, request }) => {
    const run = await replay(request, "F")
    await page.goto(`/incidents/${run.incident_ids![0]}?tab=plan`)
    await expect(page.getByText(/rollback|open_revert_pr/i).first()).toBeVisible()
    await expect(page.getByText(/not executed|proposed/i).first()).toBeVisible()
    await expect(page.getByText(/action_executed/i)).toHaveCount(0)
  })

  test("G: CONTROLLER_CONFLICT card and the Git route", async ({ page, request }) => {
    const run = await replay(request, "G")
    await page.goto(`/incidents/${run.incident_ids![0]}?tab=plan`)
    await expect(page.getByText("CONTROLLER_CONFLICT", { exact: false })).toBeVisible()
    await expect(page.getByText(/refused/i).first()).toBeVisible()
    await expect(page.getByText(/ESCALATED/).first()).toBeVisible()
  })
})
