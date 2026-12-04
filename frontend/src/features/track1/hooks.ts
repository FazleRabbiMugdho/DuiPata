"use client"

import { useQuery } from "@tanstack/react-query"
import { api, unwrap } from "@/lib/api/client"
import type { components } from "@/lib/api/schema"
import type { Budgeting, History, Reading } from "@/store/slices/track1"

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
