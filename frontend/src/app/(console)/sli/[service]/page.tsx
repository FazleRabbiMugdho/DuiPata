import type { Metadata } from "next"
import { SliPanel } from "@/features/observability/SliPanel"

export const metadata: Metadata = { title: "SLI and exclusions" }
export default function Page() {
  return <SliPanel />
}
