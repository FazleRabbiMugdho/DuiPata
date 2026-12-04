import type { Metadata } from "next"
import { LearnPage } from "@/features/track2/LearnPage"

export const metadata: Metadata = { title: "Learning" }
export default function Page() {
  return <LearnPage />
}
