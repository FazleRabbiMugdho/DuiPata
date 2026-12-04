import type { Metadata } from "next"
import { TelemetryExplorer } from "@/features/observability/TelemetryExplorer"

export const metadata: Metadata = { title: "Telemetry" }
export default function Page() {
  return <TelemetryExplorer />
}
