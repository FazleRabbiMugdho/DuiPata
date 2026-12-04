"use client"

import { create } from "zustand"
import { persist } from "zustand/middleware"
import { createTrack1Slice, track1Actions, type Track1Slice } from "./slices/observability"
import { createTrack2Slice, type Track2Slice } from "./slices/attribution"
import { createTrack3Slice, type Track3Slice } from "./slices/remediation"
import { createTrack4Slice, type Track4Slice } from "./slices/platform"

export type RoleId = "sre-oncall" | "platform-engineer" | "service-owner" | "eng-manager"

export const SEEDED_ACTORS: Record<RoleId, string> = {
  "sre-oncall": "sre-demo",
  "platform-engineer": "platform-demo",
  "service-owner": "owner-demo",
  "eng-manager": "manager-demo",
}

type Root = {
  role: RoleId
  actor: string
  setRole: (role: RoleId) => void
  /** Track 4 sets this from /me and /ready; the shell shows DegradedBanner when set. */
  degraded: null | "read-only" | "ai-unavailable" | "source-degraded"
  setDegraded: (d: Root["degraded"]) => void
} & Track1Slice & Track2Slice & Track3Slice & Track4Slice

export const useStore = create<Root>()(
  persist(
    (set) => ({
      role: "sre-oncall",
      actor: SEEDED_ACTORS["sre-oncall"],
      setRole: (role) => set({ role, actor: SEEDED_ACTORS[role] }),
      degraded: null,
      setDegraded: (degraded) => set({ degraded }),
      ...createTrack1Slice(),
      ...track1Actions((p) => set(p)),
      ...createTrack2Slice(),
      ...createTrack3Slice(),
      ...createTrack4Slice(),
    }),
    { name: "duipata-session", partialize: (s) => ({ role: s.role, actor: s.actor }) },
  ),
)
