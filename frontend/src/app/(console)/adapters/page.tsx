import type { Metadata } from "next"
import { AdapterSwap } from "@/features/platform/AdapterSwap"

export const metadata: Metadata = { title: "Adapters" }
export default function Page() {
  return <AdapterSwap />
}
