import type { Metadata } from "next"
import { SloConfig } from "@/features/track1/SloConfig"

export const metadata: Metadata = { title: "SLO config" }
export default function Page() {
  return <SloConfig />
}
