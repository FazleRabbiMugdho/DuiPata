import { expect, test } from "@playwright/test"
import { API, LIVE, SKIP } from "./live"

test.skip(!LIVE, SKIP)
test.setTimeout(420_000)

test("reseed and rename: new seed, same decisions, different IDs", async ({ page, request }) => {
  const res = await request.post(`${API}/scenarios/reseed`, {
    headers: { "X-DuiPata-Role": "sre-oncall", "X-DuiPata-Actor": "sre-demo" },
    data: { seed: 424242 },
    timeout: 300_000,
  })
  expect(res.status(), await res.text()).toBe(200)
  const body = (await res.json()) as { evaluated: boolean; same_decisions: boolean; different_ids: boolean }
  expect(body.evaluated).toBeTruthy()
  expect(body.same_decisions).toBeTruthy()
  expect(body.different_ids).toBeTruthy()

  await page.goto("/scenarios#reseed")
  await page.getByRole("spinbutton", { name: "Reseed seed" }).fill("424242")
  await page.getByRole("button", { name: /Reseed and compare/ }).click()
  await expect(page.getByText("Same decisions; different IDs.")).toBeVisible({ timeout: 300_000 })
})
