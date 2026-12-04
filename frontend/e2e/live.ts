import { expect, type APIRequestContext } from "@playwright/test"

export const API = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8080"
/** Full journeys need Tracks 1-3; this branch still ships their Stage stubs, so they skip with a reason. */
export const LIVE = process.env.E2E_FULL === "1"
export const SKIP = "needs Tracks 1-3 pipeline stages (they are Stage stubs here); run E2E_FULL=1 after the checkpoint merge"

const HEADERS = { "X-DuiPata-Role": "sre-oncall", "X-DuiPata-Actor": "sre-demo" }

export async function replay(request: APIRequestContext, scenario: string, reading: "corrected" | "part1" = "corrected") {
  const res = await request.post(`${API}/scenarios/${scenario}/replay`, { headers: HEADERS, data: { reading } })
  expect(res.status(), await res.text()).toBe(200)
  return (await res.json()) as { run_id: string; incident_ids?: string[] }
}

export async function detail(request: APIRequestContext, id: string) {
  const res = await request.get(`${API}/incidents/${id}`, { headers: HEADERS })
  expect(res.status(), await res.text()).toBe(200)
  return (await res.json()) as { incident: Record<string, unknown>; history?: { type: string; note?: string; payload?: Record<string, unknown> }[] }
}
