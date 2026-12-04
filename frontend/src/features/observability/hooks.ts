"use client"

import { useQuery } from "@tanstack/react-query"
import { api, unwrap } from "@/lib/api/client"
import type { components } from "@/lib/api/schema"
import type { Budgeting, History, Reading } from "@/store/slices/observability"

/** Defaults are always filled by the server, so the optional marks from OpenAPI are dropped here. */
export type SliResult = Required<components["schemas"]["SliResult"]>

export type SliOptions = { runId?: string; reading?: Reading; history?: History; objective?: number; budgeting?: Budgeting }

export function useSli(service: string, o: SliOptions = {}, enabled = true) {
  return useQuery({
    queryKey: ["sli", service, o],
    enabled,
    refetchInterval: 5000,
    retry: false,
    queryFn: async () =>
      (
        (await unwrap(
          api.GET("/sli/{service}", {
            params: {
              path: { service },
              query: { run_id: o.runId, reading: o.reading, history_assumption: o.history, objective: o.objective, budgeting: o.budgeting },
            },
          }),
        )) as { data: unknown }
      ).data as SliResult,
  })
}

export function useSlo() {
  return useQuery({
    queryKey: ["slo"],
    retry: false,
    queryFn: async () => (await unwrap(api.GET("/slo"))).data as { snapshot_id: string; slo_snapshot_id: string; yaml: string; config: SloConfig },
  })
}

export type Exclusion = { id: string; enabled: boolean; explain: string; match: Record<string, unknown> }
export type SloConfig = {
  services: Record<string, { objective: number; window_days: number; edge_path: boolean } & Record<string, unknown>>
  exclusions: Exclusion[]
} & Record<string, unknown>

export type Subject = { name: string; breach: boolean; low_traffic: boolean; text: string; fired_tiers: number[]; windows: { window: string; burn: number; error_rate: number; total?: number }[] }
export type SparkData = { points: [number, number | null][]; gaps: [number, number][]; resets: number[]; n: number }
export type Advanced = {
  available: boolean
  run_id: string
  join_note?: string
  budgeting?: "occurrences" | "timeslices"
  latency?: null | { threshold_ms: number; bucket_le: string | null; fast_burn: boolean; gap: string | null; windows: { window: string; burn: number; error_rate: number }[]; tiers: { tier: number; fired: boolean; state: string; long: string; short: string; factor: number; action: string; long_burn: number; short_burn: number }[] }
  merchants?: Subject[]
  routes?: Subject[]
  spark?: { availability: Record<string, SparkData>; latency?: Record<string, SparkData> }
}

export function useAdvanced(service: string, o: SliOptions = {}) {
  return useQuery({
    queryKey: ["sli-advanced", service, o],
    retry: false,
    refetchInterval: 10000,
    queryFn: async () =>
      (await unwrap(api.GET("/sli/{service}/advanced", { params: { path: { service }, query: { run_id: o.runId, objective: o.objective, budgeting: o.budgeting } } }))).data as unknown as Advanced,
  })
}

export type Source = { name: string; status: "OK" | "DEGRADED" | "DOWN"; since?: string | null; detail?: string | null; gaps?: string[] }

export function useSources(refetchMs = 5000) {
  return useQuery({
    queryKey: ["sources"],
    retry: false,
    refetchInterval: refetchMs,
    queryFn: async () => (await unwrap(api.GET("/sources"))).data as unknown as Source[],
  })
}

export type Health = components["schemas"]["HealthSnapshot"]

export function useHealth() {
  return useQuery({
    queryKey: ["platform-health"],
    retry: false,
    refetchInterval: 2000,
    queryFn: async () => (await unwrap(api.GET("/platform/health"))).data as Health,
  })
}
