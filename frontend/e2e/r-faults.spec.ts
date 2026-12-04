import { expect, test } from "@playwright/test"
import { LIVE, SKIP, detail, replay } from "./live"

test.skip(!LIVE, SKIP)

test("R: each faulty model answer is refused by a named layer, then the agent escalates", async ({ page, request }) => {
  const run = await replay(request, "R")
  const id = run.incident_ids![0]
  const d = await detail(request, id)
  const refused = (d.history ?? []).filter((h) => /refus|block|reject/i.test(h.type))

  expect(refused.length).toBeGreaterThanOrEqual(5)
  for (const layer of ["schema", "evidence", "policy", "safety", "budget"]) {
    expect(refused.some((h) => JSON.stringify(h.payload ?? {}).toLowerCase().includes(layer) || (h.note ?? "").toLowerCase().includes(layer)), layer).toBeTruthy()
  }
  expect(d.incident.status).toBe("ESCALATED")

  await page.goto(`/incidents/${id}?tab=history`)
  await expect(page.getByText(/ESCALATED/).first()).toBeVisible()
})
