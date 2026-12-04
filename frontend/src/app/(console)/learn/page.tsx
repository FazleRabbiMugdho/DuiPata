import type { Metadata } from "next"
import { LearnPage } from "@/features/attribution/LearnPage"

export const metadata: Metadata = { title: "Learning" }
export default function Page() {
  return <LearnPage />
}
