"use client"

import { useQuery } from "@tanstack/react-query"
import { EvidenceLabel, KitIcon, Sprite } from "@/components/domain"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { TRACK3_KEYS, fetchWorkerStatus, type WorkerStatus } from "@/store/slices/remediation"

/**
 * Outbox Worker & HA API Replica Tiles (Prompt 4).
 * Surfaces live worker heartbeat age, outbox queue depth, done/failed counts, and seen API replicas.
 */
export function WorkerTiles() {
  const { data, isLoading, isError } = useQuery({
    queryKey: TRACK3_KEYS.worker,
    queryFn: fetchWorkerStatus,
    refetchInterval: 5000,
    retry: false,
  })

  if (isLoading && !data) {
    return <div className="dp-skel h-36 rounded-lg" role="status" aria-busy aria-label="Loading worker tiles" />
  }

  if (isError || !data) {
    return (
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2 text-base">
            <KitIcon name="dp-outbox" size={20} className="text-brand" />
            Worker & Outbox HA Health
          </CardTitle>
          <CardDescription>
            Worker status unavailable — ensure the API and background worker are running to inspect live heartbeats and queue depth.
          </CardDescription>
        </CardHeader>
      </Card>
    )
  }

  const status: WorkerStatus = data
  const hbHealthy = status.heartbeat_age_s !== null && status.heartbeat_age_s !== undefined && status.heartbeat_age_s < 15

  return (
    <Card className="dp-wm-corner-leaf">
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2 text-base">
            <Sprite name="pulse" size={18} play={hbHealthy ? "loop" : "once"} className="text-brand" />
            Worker & Outbox HA Health
          </CardTitle>
          <div className="flex items-center gap-2">
            {hbHealthy ? <span className="m27-live" role="img" aria-label="Worker heartbeat active" /> : null}
            <EvidenceLabel kind="measured" />
          </div>
        </div>
        <CardDescription>
          Transactional outbox worker (<span className="font-mono">{status.instance ?? "worker@duipata"}</span>) and active API replicas.
        </CardDescription>
      </CardHeader>

      <CardContent className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
        <div className="rounded-md border border-line bg-[var(--surface-2)] p-3">
          <div className="dp-caps text-muted-2">Worker heartbeat age</div>
          <div className="mt-1 font-mono text-base font-semibold num">
            {status.heartbeat_age_s !== null && status.heartbeat_age_s !== undefined
              ? `${status.heartbeat_age_s.toFixed(1)}s`
              : "n/a"}
          </div>
        </div>

        <div className="rounded-md border border-line bg-[var(--surface-2)] p-3">
          <div className="dp-caps text-muted-2">Queue depth</div>
          <div className="mt-1 font-mono text-base font-semibold num">{status.queue_depth}</div>
          <div className="font-mono text-[11px] text-muted-2">
            oldest: {status.oldest_age_s !== null && status.oldest_age_s !== undefined ? `${status.oldest_age_s}s` : "none"}
          </div>
        </div>

        <div className="rounded-md border border-line bg-[var(--surface-2)] p-3">
          <div className="dp-caps text-muted-2">Processed</div>
          <div className="mt-1 flex items-baseline gap-2 font-mono text-base font-semibold num">
            <span className="voice-m">{status.done} done</span>
            <span className={status.failed > 0 ? "voice-d" : "text-muted-2"}>{status.failed} fail</span>
          </div>
        </div>

        <div className="rounded-md border border-line bg-[var(--surface-2)] p-3">
          <div className="dp-caps text-muted-2">API replicas seen</div>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {status.api_instances_seen && status.api_instances_seen.length > 0 ? (
              status.api_instances_seen.map((inst) => (
                <Badge key={inst} variant="outline" className="font-mono text-[11px] voice-m">
                  {inst}
                </Badge>
              ))
            ) : (
              <span className="font-mono text-muted-2">none yet</span>
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  )
}
