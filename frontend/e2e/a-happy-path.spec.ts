import { expect, test } from "@playwright/test"
import { LIVE, SKIP, detail, replay } from "./live"

test.describe("A happy path", () => {
  test.skip(!LIVE, SKIP)

  test("replay A → four answers → SLI 142× → DestinationRule → human_recency → approve → verify → close", async ({ page, request }) => {
    const run = await replay(request, "A")
    expect(run.incident_ids?.length).toBe(1)
    const id = run.incident_ids![0]

    await page.goto("/")
    for (const q of ["What is burning", "What is broken", "What to do next", "What is already handled"]) {
      await expect(page.getByRole("region", { name: q })).toBeVisible()
    }
    await expect(page.getByRole("region", { name: "What is burning" })).toContainText("142")
    await expect(page.getByRole("region", { name: "What is broken" })).toContainText("DestinationRule/ledger-service")

    await page.goto(`/incidents/${id}?tab=sli`)
    await expect(page.getByRole("tab", { name: "SLI and burn", selected: true })).toBeVisible()
    await expect(page.getByText("142", { exact: false }).first()).toBeVisible()

    await page.getByRole("tab", { name: "Attribution" }).click()
    await expect(page.getByText("DestinationRule", { exact: false }).first()).toBeVisible()
    await expect(page.getByText("ledger-service", { exact: false }).first()).toBeVisible()

    await page.getByRole("tab", { name: "Plan and safety" }).click()
    await expect(page.getByText("human_recency", { exact: false }).first()).toBeVisible()
    await expect(page.getByText("REQUIRE_APPROVAL", { exact: false }).first()).toBeVisible()

    await page.getByRole("combobox", { name: /Role:/ }).click()
    await page.getByRole("option", { name: /Platform engineer/ }).click()
    await page.getByLabel(/Operator rationale/).fill("e2e: exact args reviewed")
    await page.getByRole("button", { name: /^Approve/ }).click()
    await page.getByRole("button", { name: /^Execute/ }).click()
    await expect(page.getByText("VERIFYING", { exact: false }).first()).toBeVisible({ timeout: 30_000 })

    await page.getByRole("combobox", { name: /Role:/ }).click()
    await page.getByRole("option", { name: /On-call SRE/ }).click()
    await page.getByRole("button", { name: /^Close/ }).click()
    await expect(page.getByText("RESOLVED", { exact: false }).first()).toBeVisible()

    const d = await detail(request, id)
    expect(d.incident.status).toBe("RESOLVED")
  })
})
