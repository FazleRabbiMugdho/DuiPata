import type { Metadata } from "next"
import { AdapterSwap } from "@/features/track4/AdapterSwap"

export const metadata: Metadata = { title: "Adapters" }
export default function Page() {
  return <AdapterSwap />
}
