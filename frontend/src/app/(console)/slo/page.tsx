import type { Metadata } from "next"
import { SloConfig } from "@/features/observability/SloConfig"

export const metadata: Metadata = { title: "SLO config" }
export default function Page() {
  return <SloConfig />
}
