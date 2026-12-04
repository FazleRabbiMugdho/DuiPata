"use client"

import { useState } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { KitIcon, Sprite } from "@/components/domain"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Textarea } from "@/components/ui/textarea"
import { cn } from "@/lib/utils"
import { useStore } from "@/store"
import {
  TRACK3_KEYS,
  fetchAutonomy,
  normalizeApiError,
  toggleKillSwitch,
} from "@/store/slices/remediation"

/**
 * Global Kill Switch control (R5).
 * Only Approve and Kill Switch are filled amber (bg-human / --accent).
 */
export function KillSwitch({ embedded = false }: { embedded?: boolean } = {}) {
  const role = useStore((s) => s.role)
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [rationale, setRationale] = useState("")
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  const { data } = useQuery({
    queryKey: TRACK3_KEYS.autonomy,
    queryFn: fetchAutonomy,
    retry: false,
    staleTime: 10_000,
  })

  const killSwitchOn = Boolean(data?.kill_switch)
  const canToggle = role === "sre-oncall"

  const mutation = useMutation({
    mutationFn: toggleKillSwitch,
    onSuccess: (res) => {
      queryClient.setQueryData(TRACK3_KEYS.autonomy, (prev: typeof data) => ({
        default: prev?.default ?? "L1",
        per_incident: prev?.per_incident ?? {},
        kill_switch: res.on,
      }))
      void queryClient.invalidateQueries({ queryKey: ["track3"] })
      setRationale("")
      setErrorMsg(null)
      setOpen(false)
    },
    onError: (err) => {
      const norm = normalizeApiError(err)
      setErrorMsg(norm ? `${norm.code}: ${norm.message}` : "Failed to toggle kill switch")
    },
  })

  function handleConfirm() {
    const clean = rationale.trim()
    if (!clean) {
      setErrorMsg("Rationale is required before toggling the global kill switch.")
      return
    }
    setErrorMsg(null)
    mutation.mutate({ on: !killSwitchOn, rationale: clean })
  }

  return (
    <>
      <Button
        type="button"
        aria-label={embedded ? "Scenario kill switch" : "Kill switch"}
        aria-pressed={killSwitchOn}
        onClick={() => {
          setErrorMsg(null)
          setOpen(true)
        }}
        className={cn(
          "min-h-11 gap-1.5 rounded-md border-0 px-3 text-xs font-semibold bg-human",
          killSwitchOn && "ring-2 ring-[var(--danger)] ring-offset-1"
        )}
        style={{ backgroundColor: "var(--accent)", color: "var(--on-accent)" }}
      >
        <KitIcon name="dp-kill" size={16} />
        <span>Kill switch</span>
        {killSwitchOn ? (
          <span className="rounded px-1 py-0.5 font-mono text-[10px]" style={{ backgroundColor: "var(--danger)", color: "var(--on-brand)" }}>
            ON
          </span>
        ) : null}
      </Button>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="dp-kill-hazard sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Sprite name="lever" size={22} play="once" />
              {killSwitchOn ? "Disable Global Kill Switch" : "Engage Global Kill Switch"}
            </DialogTitle>
            <DialogDescription>
              {killSwitchOn
                ? "Restores configured autonomy levels across active incidents."
                : "Drops every incident immediately to L0 (observe only) and halts all remediation writes."}
            </DialogDescription>
          </DialogHeader>

          {killSwitchOn ? (
            <div className="pattern-A8 m22-stop rounded-md border border-[var(--danger)] p-3 text-xs font-semibold" style={{ color: "var(--danger)" }}>
              Kill switch ON — all incidents at L0
            </div>
          ) : null}

          {!canToggle ? (
            <p className="rounded-md border border-line bg-[var(--surface-2)] p-2.5 text-xs text-muted-foreground">
              Role <span className="font-mono">{role}</span> may inspect status; only <span className="font-mono">sre-oncall</span> may engage or clear the kill switch.
            </p>
          ) : null}

          <div className="space-y-1.5">
            <label htmlFor="killswitch-rationale" className="text-xs font-medium text-muted-2">
              Rationale (required, audited)
            </label>
            <Textarea
              id="killswitch-rationale"
              rows={3}
              value={rationale}
              onChange={(e) => setRationale(e.target.value)}
              placeholder={killSwitchOn ? "Why is it safe to lift the L0 freeze?" : "Why must all automation stop immediately?"}
            />
          </div>

          {errorMsg ? (
            <p role="alert" className="text-xs font-medium" style={{ color: "var(--danger)" }}>
              {errorMsg}
            </p>
          ) : null}

          <DialogFooter>
            <Button type="button" variant="outline" className="min-h-11" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button
              type="button"
              disabled={!canToggle || mutation.isPending}
              onClick={handleConfirm}
              className="min-h-11 border-0 font-semibold bg-human"
              style={{ backgroundColor: "var(--accent)", color: "var(--on-accent)" }}
            >
              {mutation.isPending
                ? "Applying..."
                : killSwitchOn
                  ? "Confirm Lift Kill Switch"
                  : "Confirm Engage Kill Switch"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}
