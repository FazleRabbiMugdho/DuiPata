import type { IconName } from "@/lib/icon-names"

export type NavGroup = "Command" | "Observe" | "Govern" | "Labs"
export type NavItem = { href: string; label: string; icon: IconName; screen: string; group: NavGroup; match: (path: string) => boolean }

export const NAV_GROUPS: NavGroup[] = ["Command", "Observe", "Govern", "Labs"]

/** §1.11 routes grouped by operational duty. */
export const NAV: NavItem[] = [
  { href: "/", label: "Command center", icon: "dp-mark", screen: "S1", group: "Command", match: (p) => p === "/" || p.startsWith("/incidents") },
  { href: "/sli/payments-api", label: "SLI and exclusions", icon: "dp-burn", screen: "S3", group: "Observe", match: (p) => p.startsWith("/sli") },
  { href: "/telemetry", label: "Telemetry", icon: "dp-query", screen: "", group: "Observe", match: (p) => p.startsWith("/telemetry") },
  { href: "/health", label: "Platform health", icon: "dp-collector", screen: "S9", group: "Observe", match: (p) => p.startsWith("/health") },
  { href: "/slo", label: "SLO config", icon: "dp-budget", screen: "S8", group: "Govern", match: (p) => p.startsWith("/slo") },
  { href: "/learn", label: "Learning", icon: "dp-correction", screen: "", group: "Govern", match: (p) => p.startsWith("/learn") },
  { href: "/adapters", label: "Adapters", icon: "dp-allowlist", screen: "", group: "Govern", match: (p) => p.startsWith("/adapters") },
  { href: "/scenarios", label: "Scenarios", icon: "dp-replay", screen: "S10", group: "Labs", match: (p) => p.startsWith("/scenarios") },
  { href: "/design", label: "Design kit", icon: "dp-rule", screen: "DK", group: "Labs", match: (p) => p.startsWith("/design") },
]
