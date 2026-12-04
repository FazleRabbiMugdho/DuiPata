"use client"

import { useState } from "react"
import { EmptyState } from "@/components/domain/EmptyState"
import { EvidenceLabel } from "@/components/domain/EvidenceLabel"
import { PageHeader } from "@/components/domain/PageHeader"
import { TwoVoice } from "@/components/domain/Voice"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { api, unwrap } from "@/lib/api/client"
import type { components } from "@/lib/api/schema"
import { useStore } from "@/store"
import { toast } from "sonner"
import { useMutation } from "@tanstack/react-query"
import { useLive } from "./useLive"

type Matrix = components["schemas"]["AdapterMatrix"]

export function AdapterSwap() {
  const role = useStore((s) => s.role)
  const canSwap = role === "platform-engineer"
  const { data: matrix, isLoading, isError } = useLive<Matrix>(["adapters"], () => unwrap(api.GET("/adapters")))
  const [changes, setChanges] = useState<Record<string, string>>({})

  const apply = useMutation({
    mutationFn: async (next: Record<string, string>) => {
      await unwrap(api.PUT("/adapters", { body: { changes: next } }))
      return (await unwrap(api.POST("/adapters/reload"))).data as Matrix
    },
    onSuccess: (_reloaded, applied) => {
      setChanges({})
      const summary = Object.entries(applied).map(([port, to]) => {
        const from = matrix?.ports.find((p) => p.port === port)?.current ?? "?"
        return `${port}: ${from} → ${to}`
      }).join("; ")
      toast.success(`${summary} (adapter_swapped recorded)`, { description: "Ports rebuilt from config/adapters.yaml; no code change." })
    },
    onError: (e) => toast.error(e instanceof Error ? e.message : "Adapter swap failed", { description: "Only the platform engineer may swap adapters, and the adapter must be registered." }),
  })

  const dirty = Object.keys(changes).length > 0

  const header = (
    <PageHeader
      eyebrow="Adapter swap · /adapters"
      title={<TwoVoice machine="Swap a port with config." human="No code change." />}
      lead="Every port is built from config/adapters.yaml by the one composition root. A swap writes the file, reloads the ports and records an adapter_swapped event."
      actions={<EvidenceLabel kind="implemented" />}
    />
  )

  if (isLoading && !matrix) {
    return (
      <div className="m1-enter">
        {header}
        <div className="h-48 animate-pulse rounded-lg bg-surface-2" role="status" aria-busy aria-label="Loading adapters" />
      </div>
    )
  }

  if (isError || !matrix) {
    return (
      <div className="m1-enter">
        {header}
        <EmptyState title="Adapters matrix unavailable" next="Ensure the backend API is running to inspect and reload config/adapters.yaml." />
      </div>
    )
  }

  return (
    <div className="m1-enter">
      {header}

      <div className="overflow-x-auto rounded-lg border border-line bg-surface" tabIndex={0} role="region" aria-label="Adapters matrix">
        <table className="w-full min-w-[640px] text-sm">
          <caption className="sr-only">Port to adapter matrix</caption>
          <thead className="text-left text-muted-2"><tr className="border-b border-line">
            <th scope="col" className="px-3 py-2 font-medium">Port</th>
            <th scope="col" className="px-3 py-2 font-medium">Current</th>
            <th scope="col" className="px-3 py-2 font-medium">Change to</th>
            <th scope="col" className="px-3 py-2 font-medium">Options</th>
          </tr></thead>
          <tbody>
            {matrix.ports.map((p) => (
              <tr key={p.port} className="border-b border-line/60 last:border-0">
                <td className="px-3 py-2 font-mono">{p.port}</td>
                <td className="px-3 py-2 font-mono">{p.current}</td>
                <td className="px-3 py-2">
                  <Select value={changes[p.port] ?? p.current} onValueChange={(v) => setChanges((c) => ({ ...c, [p.port]: v }))} disabled={!canSwap}>
                    <SelectTrigger className="h-11 w-44" aria-label={`${p.port}: ${changes[p.port] ?? p.current}`} title={canSwap ? undefined : "Requires the platform engineer role."}>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {p.options.map((o) => <SelectItem key={o} value={o} className="min-h-11 font-mono">{o}</SelectItem>)}
                    </SelectContent>
                  </Select>
                </td>
                <td className="px-3 py-2 font-mono text-xs text-muted-2">{p.options.join(" · ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <button type="button" disabled={!canSwap || !dirty || apply.isPending} onClick={() => apply.mutate(changes)}
          title={canSwap ? "Write config/adapters.yaml, then reload the ports" : "Requires the platform engineer role."}
          className="inline-flex min-h-11 items-center rounded-md border border-human bg-surface-2 px-4 text-sm font-semibold disabled:opacity-50">
          {apply.isPending ? "Swapping…" : "Change"}
        </button>
        {dirty ? <button type="button" onClick={() => setChanges({})} className="inline-flex min-h-11 items-center px-3 text-sm underline-offset-4 hover:underline">Reset</button> : null}
        {!canSwap ? <p className="text-sm text-muted-2">Swapping requires the <b>platform-engineer</b> role. Switch role in the top bar.</p> : null}
      </div>

      {matrix.endpoints ? (
        <section aria-label="Adapter endpoints" className="mt-6 rounded-lg border border-line bg-surface p-4">
          <h2 className="dp-caps mb-2 text-muted-2">Where the live adapters point</h2>
          <dl className="grid gap-1 font-mono text-xs sm:grid-cols-2">{Object.entries(matrix.endpoints).map(([k, v]) => (
            <div key={k} className="flex gap-2"><dt className="text-muted-2">{k}</dt><dd className="break-all">{v}</dd></div>
          ))}</dl>
        </section>
      ) : null}

      <p className="mt-6 text-sm text-muted-foreground">The same incident is then replayed from Scenarios; the decision must not change. A live backend that is unreachable is reported by its own health route, not guessed here.</p>
    </div>
  )
}
