"use client"

import { useQuery } from "@tanstack/react-query"
import { KitIcon } from "./KitIcon"
import type { IconName } from "@/lib/icon-names"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { api, unwrap } from "@/lib/api/client"
import { SEEDED_ACTORS, useStore, type RoleId } from "@/store"

const FALLBACK: { role: RoleId; label: string }[] = [
  { role: "sre-oncall", label: "On-call SRE" },
  { role: "platform-engineer", label: "Platform engineer" },
  { role: "service-owner", label: "Service owner" },
  { role: "eng-manager", label: "Engineering manager" },
]
const ICON: Record<RoleId, IconName> = {
  "sre-oncall": "dp-role-sre", "platform-engineer": "dp-role-platform", "service-owner": "dp-role-owner", "eng-manager": "dp-role-manager",
}

/** The four seeded roles (no real auth). The choice is sent as X-DuiPata-Role and X-DuiPata-Actor on every request. */
export function RoleSwitcher() {
  const role = useStore((s) => s.role)
  const setRole = useStore((s) => s.setRole)
  const { data } = useQuery({
    queryKey: ["roles"],
    queryFn: async () => (await unwrap(api.GET("/roles"))).data,
    staleTime: 60_000,
    retry: false,
  })
  const roles = data?.length ? data.map((r) => ({ role: r.role as RoleId, label: r.label })) : FALLBACK
  return (
    <Select value={role} onValueChange={(v) => setRole(v as RoleId)}>
      <SelectTrigger className="h-11 min-w-0 gap-2 border-line bg-surface hover:bg-surface-2" aria-label={`Role: ${roles.find((r) => r.role === role)?.label ?? role}. Acting as ${SEEDED_ACTORS[role]}`}>
        <KitIcon name={ICON[role]} size={20} className="text-brand" />
        <SelectValue>{roles.find((r) => r.role === role)?.label ?? role}</SelectValue>
      </SelectTrigger>
      <SelectContent>
        {roles.map((r) => (
          <SelectItem key={r.role} value={r.role} className="min-h-11">
            <span className="flex items-center gap-2"><KitIcon name={ICON[r.role]} size={16} />{r.label}<span className="font-mono text-xs text-muted-2">{SEEDED_ACTORS[r.role]}</span></span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}
