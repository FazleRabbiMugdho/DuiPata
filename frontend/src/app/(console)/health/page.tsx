import type { Metadata } from "next"
import { HealthPage } from "@/features/track1/HealthPage"

export const metadata: Metadata = { title: "Platform health" }
export default function Page() {
  return <HealthPage />
}
