import type { Metadata } from "next"
import { TelemetryExplorer } from "@/features/track1/TelemetryExplorer"

export const metadata: Metadata = { title: "Telemetry" }
export default function Page() {
  return <TelemetryExplorer />
}
