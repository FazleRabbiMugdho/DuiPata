import type { Metadata } from "next"
import { CommandCenter } from "@/features/track4/CommandCenter"

export const metadata: Metadata = { title: "Command center" }
export default function Page() {
  return <CommandCenter />
}
