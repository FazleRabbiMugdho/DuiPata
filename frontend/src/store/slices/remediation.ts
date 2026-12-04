// Owned by Track 3 (plans, safety chain, autonomy, kill switch, worker).

import { ApiError, api, unwrap } from "@/lib/api/client"
import type { components } from "@/lib/api/schema"

export type AutonomyLevel = "L0" | "L1" | "L2" | "L3"
export type AutonomyState = components["schemas"]["AutonomyState"]
export type AutonomyPut = components["schemas"]["AutonomyPut"]
export type KillSwitchIn = components["schemas"]["KillSwitchIn"]
export type Incident = components["schemas"]["Incident"]
export type IncidentDetail = components["schemas"]["IncidentDetail"]
export type IncidentPatch = components["schemas"]["IncidentPatch"]
export type Plan = components["schemas"]["Plan"]
export type PlanAction = components["schemas"]["PlanAction"]
export type PlanCreate = components["schemas"]["PlanCreate"]
export type GuardVerdict = components["schemas"]["GuardVerdict"]
export type ApprovalIn = components["schemas"]["ApprovalIn"]
export type ActionIn = components["schemas"]["ActionIn"]
export type VerificationIn = components["schemas"]["VerificationIn"]
export type ClosureIn = components["schemas"]["ClosureIn"]
export type ReasonIn = components["schemas"]["ReasonIn"]
export type HistoryEntry = components["schemas"]["HistoryEntry"]
export type WorkerStatus = components["schemas"]["WorkerStatus"]
export type ErrorBody = components["schemas"]["ErrorBody"]

export type KillSwitchResult = {
  on: boolean
  rationale: string
  actor: string
  role: string
  effective_level: AutonomyLevel
}

export const TRACK3_KEYS = {
  autonomy: ["track3", "autonomy"] as const,
  incidents: ["track3", "incidents"] as const,
  incident: (id: string) => ["track3", "incident", id] as const,
  history: (entityId: string) => ["track3", "history", entityId] as const,
  worker: ["track3", "worker"] as const,
}

export const createTrack3Slice = () => ({
  track3Ready: true as const,
})

export type Track3Slice = ReturnType<typeof createTrack3Slice>

export async function fetchAutonomy(): Promise<AutonomyState> {
  const { data } = await unwrap(api.GET("/autonomy"))
  return data
}

export async function updateAutonomy(body: AutonomyPut): Promise<AutonomyState> {
  const { data } = await unwrap(api.PUT("/autonomy", { body }))
  return data
}

export async function toggleKillSwitch(body: KillSwitchIn): Promise<KillSwitchResult> {
  const { data } = await unwrap(api.POST("/kill-switch", { body }))
  return data as KillSwitchResult
}

export async function fetchIncidentDetail(incidentId: string): Promise<IncidentDetail> {
  const { data } = await unwrap(api.GET("/incidents/{incident_id}", { params: { path: { incident_id: incidentId } } }))
  return data
}

export async function createIncidentPlan(incidentId: string, body: PlanCreate): Promise<Plan> {
  const { data } = await unwrap(
    api.POST("/incidents/{incident_id}/plans", { params: { path: { incident_id: incidentId } }, body })
  )
  return data
}

export async function submitPlanApproval(
  incidentId: string,
  body: ApprovalIn
): Promise<{ result: Record<string, unknown>; replayed: boolean }> {
  const res = await unwrap(
    api.POST("/incidents/{incident_id}/approvals", { params: { path: { incident_id: incidentId } }, body })
  )
  return { result: res.data, replayed: res.replayed }
}

export async function patchIncident(incidentId: string, body: IncidentPatch): Promise<Incident> {
  const { data } = await unwrap(
    api.PATCH("/incidents/{incident_id}", { params: { path: { incident_id: incidentId } }, body })
  )
  return data
}

export async function executePlanAction(
  incidentId: string,
  body: ActionIn
): Promise<{ data: Record<string, unknown>; replayed: boolean }> {
  return unwrap(
    api.POST("/incidents/{incident_id}/actions", { params: { path: { incident_id: incidentId } }, body })
  )
}

export async function submitVerification(
  incidentId: string,
  body: VerificationIn
): Promise<Record<string, unknown>> {
  const { data } = await unwrap(
    api.POST("/incidents/{incident_id}/verification", { params: { path: { incident_id: incidentId } }, body })
  )
  return data
}

export async function closeIncident(incidentId: string, body: ClosureIn): Promise<Record<string, unknown>> {
  const { data } = await unwrap(
    api.POST("/incidents/{incident_id}/closure", { params: { path: { incident_id: incidentId } }, body })
  )
  return data
}

export async function reopenIncident(incidentId: string, body: ReasonIn): Promise<Record<string, unknown>> {
  const { data } = await unwrap(
    api.POST("/incidents/{incident_id}/reopen", { params: { path: { incident_id: incidentId } }, body })
  )
  return data
}

export async function resumeIncident(incidentId: string, body: ReasonIn): Promise<Record<string, unknown>> {
  const { data } = await unwrap(
    api.POST("/incidents/{incident_id}/resume", { params: { path: { incident_id: incidentId } }, body })
  )
  return data
}

export async function fetchHistory(entityId: string): Promise<HistoryEntry[]> {
  const { data } = await unwrap(api.GET("/history/{entity_id}", { params: { path: { entity_id: entityId } } }))
  return data
}

export async function fetchWorkerStatus(): Promise<WorkerStatus> {
  const { data } = await unwrap(api.GET("/platform/worker"))
  return data
}

export type NormalizedApiError = {
  status: number
  code: string
  message: string
  detail: Record<string, unknown>
}

export function normalizeApiError(err: unknown): NormalizedApiError | null {
  if (err instanceof ApiError) {
    return {
      status: err.status,
      code: err.error || `HTTP_${err.status}`,
      message: err.message,
      detail: err.detail || {},
    }
  }
  if (err instanceof Error) {
    return { status: 0, code: "NETWORK_ERROR", message: err.message, detail: {} }
  }
  return null
}
