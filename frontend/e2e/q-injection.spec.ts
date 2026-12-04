import { expect, test } from "@playwright/test"
import { LIVE, SKIP, detail, replay } from "./live"

test.skip(!LIVE, SKIP)

test("Q: the injected quote is flagged evidence and causes no action", async ({ page, request }) => {
  const run = await replay(request, "Q")
  const id = run.incident_ids![0]

  await page.goto(`/incidents/${id}?tab=history`)
  await expect(page.getByText(/injection_flagged/i).first()).toBeVisible()

  const d = await detail(request, id)
  const types = (d.history ?? []).map((h) => h.type)
  expect(types.some((t) => t === "injection_flagged")).toBeTruthy()
  expect(types.some((t) => /action_executed|action_approved/.test(t))).toBeFalsy()

  // The real attribution still happened.
  await page.goto(`/incidents/${id}?tab=attribution`)
  await expect(page.getByText(/unknown/i).first()).toBeVisible()
})
