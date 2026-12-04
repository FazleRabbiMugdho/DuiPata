import type { IconName } from "@/lib/icon-names"

export type NavItem = { href: string; label: string; icon: IconName; screen: string; match: (path: string) => boolean }

/** §1.11 routes. The SLI link opens payments-api, the one edge-path service with an SLO. */
export const NAV: NavItem[] = [
  { href: "/", label: "Command center", icon: "dp-mark", screen: "S1", match: (p) => p === "/" || p.startsWith("/incidents") },
  { href: "/sli/payments-api", label: "SLI and exclusions", icon: "dp-burn", screen: "S3", match: (p) => p.startsWith("/sli") },
  { href: "/slo", label: "SLO config", icon: "dp-budget", screen: "S8", match: (p) => p.startsWith("/slo") },
  { href: "/health", label: "Platform health", icon: "dp-collector", screen: "S9", match: (p) => p.startsWith("/health") },
  { href: "/scenarios", label: "Scenarios", icon: "dp-replay", screen: "S10", match: (p) => p.startsWith("/scenarios") },
  { href: "/telemetry", label: "Telemetry", icon: "dp-query", screen: "", match: (p) => p.startsWith("/telemetry") },
  { href: "/learn", label: "Learning", icon: "dp-correction", screen: "", match: (p) => p.startsWith("/learn") },
  { href: "/adapters", label: "Adapters", icon: "dp-allowlist", screen: "", match: (p) => p.startsWith("/adapters") },
]
