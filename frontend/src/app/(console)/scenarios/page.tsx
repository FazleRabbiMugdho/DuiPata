import type { Metadata } from "next"
import { ScenarioRunner } from "@/features/platform/ScenarioRunner"

export const metadata: Metadata = { title: "Scenarios" }
export default function Page() {
  return <ScenarioRunner />
}
