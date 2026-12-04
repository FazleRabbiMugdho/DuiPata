import type { Metadata } from "next"
import { ScenarioRunner } from "@/features/track4/ScenarioRunner"

export const metadata: Metadata = { title: "Scenarios" }
export default function Page() {
  return <ScenarioRunner />
}
